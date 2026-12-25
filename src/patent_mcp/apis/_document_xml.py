"""書類Zip（1-8 特許申請書類・1-9 特許発送書類）内XMLの解析と本文テキスト化
（SPEC.md 3.15, 3.16）。

Zipはメモリ上で読み、ディスクには展開しない。タグは名前空間を除いたローカル名で
照合する。仕様書・DTDは `docs/xml_spec/` を参照。
"""

from __future__ import annotations

import io
import logging
import posixpath
import re
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass, field
from html.entities import name2codepoint

from ..document_codes import get_document_code_name

logger = logging.getLogger(__name__)

#: 展開後の合計サイズの上限（異常に大きいZipでメモリを使い切らないため）
MAX_UNCOMPRESSED_BYTES = 200 * 1024 * 1024

_FOLDER_RE = re.compile(r"(?P<code>[A-Z][0-9A-Z]+)_(?P<number>[0-9A-Za-z]+)")
#: 発送書類のファイル名（例 `06108061091-jpntce.xml`）
_NOTICE_FILE_RE = re.compile(r"(?P<number>[0-9A-Za-z]+)-jpntce")
_XML_DECLARATION_RE = re.compile(rb"^\s*<\?xml[^>]*?\?>")
_ENCODING_RE = re.compile(rb"""encoding\s*=\s*["']([A-Za-z0-9._-]+)["']""")

#: SPEC：jp:way-of-amendment の値
WAY_OF_AMENDMENT = {"1": "追加", "2": "削除", "3": "変更"}

#: jp:contents-of-amendment の kind-of-document 属性 → 補正対象の書類名
_AMENDED_DOCUMENTS = {
    "description": "明細書",
    "claims": "特許請求の範囲",
    "drawings": "図面",
    "abstract": "要約書",
}

#: 特許査定の固有項目（査定固有部・参考情報）。有無を示す要素と、一覧の要素の見出し
_DECISION_FLAGS = {
    "exist-of-reference-doc": "参考文献",
    "patent-law-section30": "特許法第30条適用",
    "change-flag-invention-title": "発明の名称の変更",
}
_DECISION_LISTS = {
    "ipc-article": "国際特許分類",
    "classification-article": "併記特許分類",
    "fi-article": "FI",
    "deposit-article": "菌寄託",
    "parent-application-article": "原出願",
    "field-of-search-article": "調査分野",
    "patent-reference-article": "参考特許文献",
    "reference-books-article": "参考図書雑誌",
    "exceptions-to-lack-of-novelty-art": "新規性喪失の例外",
}

#: 本文の前に見出しを付ける要素
_HEADINGS = {
    "description": "【書類名】明細書",
    "claims": "【書類名】特許請求の範囲",
    "abstract": "【書類名】要約書",
    "drawings": "【書類名】図面",
    "technical-field": "【技術分野】",
    "background-art": "【背景技術】",
    "citation-list": "【先行技術文献】",
    "patent-literature": "【特許文献】",
    "non-patent-literature": "【非特許文献】",
    "disclosure": "【発明の開示】",
    "summary-of-invention": "【発明の概要】",
    "tech-problem": "【発明が解決しようとする課題】",
    "tech-solution": "【課題を解決するための手段】",
    "advantageous-effects": "【発明の効果】",
    "description-of-drawings": "【図面の簡単な説明】",
    "description-of-embodiments": "【発明を実施するための形態】",
    "best-mode": "【発明を実施するための最良の形態】",
    "mode-for-invention": "【発明を実施するための形態】",
    "embodiments-example": "【実施例】",
    "industrial-applicability": "【産業上の利用可能性】",
    "reference-signs-list": "【符号の説明】",
    "reference-to-deposited-biological-material": "【受託番号】",
    "sequence-list-text": "【配列表フリーテキスト】",
    "abst-problem": "【課題】",
    "abst-solution": "【解決手段】",
    "proof-means": "【証拠方法】",
    "submission-object-list-article": "【提出物件の目録】",
}

#: num属性を使って番号付きの見出しにする要素
_NUMBERED = {
    "claim": "請求項",
    "figure": "図",
    "tables": "表",
    "maths": "数",
    "chemistry": "化",
    "patcit": "特許文献",
    "nplcit": "非特許文献",
}

#: 独立した行として扱う要素（上記の見出し付き要素も含む）
_BLOCKS = {
    "p", "heading", "li", "dt", "dd", "row", "claim-text", "invention-title",
    "opinion-contents-article", "amendment-group", "contents-of-amendment",
    "list-group", "dtext", "document-name",
    "conclusion-part-article", "drafting-body", "administrative-appeal-sentence",
    *_HEADINGS, *_NUMBERED,
}  # fmt: skip

#: 下線は補正箇所、上付き・下付きは式や化学式の意味を持つため、タグのまま残す
_KEEP_TAGS = {"u", "sup", "sub"}

#: 返却しない個人・決済情報
_REDACTED = {
    "address": "住所",
    "office-address": "住所",
    "phone": "電話番号",
    "fax": "ファクシミリ番号",
    "contact": "連絡先",
    "account": "納付番号等",
}

#: 一覧の項目として別に返す、または本文として意味を持たない要素
_METADATA_TAGS = {
    "document-code", "file-reference-id", "submission-date", "addressed-to-person",
    "indication-of-case-article", "proof-necessity", "applicants", "agents",
    "dispatch-number", "dispatch-date", "submit-date-of-amendment",
    "num-claim-decrease-amendment", "num-claim-increase-amendment",
    "share-rate", "charge-article", "amendment-charge-article",
}  # fmt: skip


class DocumentZipError(Exception):
    """Zip全体を読めない場合のエラー。"""


@dataclass
class ParsedDocument:
    document_id: str
    info: dict
    text: str
    warnings: list[str] = field(default_factory=list)


def _local(name: object) -> str:
    """`{namespace}tag` からローカル名を取り出す（コメント等は空文字）。

    発送書類のVer1.1（2021年以降）は、Ver1.0と同じ構造でタグ名の末尾に `-rn` が付く。
    両方を同じ処理で読めるよう、ここで取り除く。
    """
    return name.rsplit("}", 1)[-1].removesuffix("-rn") if isinstance(name, str) else ""


def _attr(el: ET.Element, name: str) -> str:
    for key, value in el.attrib.items():
        if _local(key) == name:
            return value.strip()
    return ""


def _find(el: ET.Element, *path: str) -> ET.Element | None:
    """ローカル名のパスで直下の子を順にたどる。"""
    current: ET.Element | None = el
    for name in path:
        if current is None:
            return None
        current = next((c for c in current if _local(c.tag) == name), None)
    return current


def _find_text(el: ET.Element, *path: str) -> str:
    found = _find(el, *path)
    return "".join(found.itertext()).strip() if found is not None else ""


def _iter(el: ET.Element, name: str) -> list[ET.Element]:
    return [e for e in el.iter() if _local(e.tag) == name]


def parse_xml(raw: bytes) -> tuple[ET.Element, list[str]]:
    """文字コードを判別してXMLを解析する。

    標準のXMLパーサはShift_JISのバイト列を直接扱えないため、先に文字列へ復号し、
    XML宣言を取り除いてから渡す。DTDは読み込まないので、DTDで定義される文字実体
    （`&alpha;` 等）はHTMLの実体表で補う。
    """
    warnings: list[str] = []
    declaration = _XML_DECLARATION_RE.match(raw)
    declared = _ENCODING_RE.search(declaration.group(0)) if declaration else None
    encoding = declared.group(1).decode("ascii").lower() if declared else "utf-8-sig"
    if encoding.replace("-", "_") in {"shift_jis", "sjis", "x_sjis", "windows_31j", "ms932"}:
        encoding = "cp932"  # 「①」「～」等の機種依存文字を含めて復号する

    body = raw[declaration.end() :] if declaration else raw
    try:
        text = body.decode(encoding)
    except (UnicodeDecodeError, LookupError):
        try:
            text = body.decode("cp932" if encoding != "cp932" else "utf-8")
        except UnicodeDecodeError:
            text = body.decode("cp932", errors="replace")
            warnings.append("一部の文字を復号できなかったため、「\ufffd」に置き換えました。")

    parser = ET.XMLParser()
    parser.entity.update({name: chr(code) for name, code in name2codepoint.items()})
    return ET.fromstring(text.lstrip("\ufeff \t\r\n"), parser=parser), warnings


# --- 本文のテキスト化 ---


def _clean(text: str | None) -> str:
    """整形用の改行・字下げを除く（文書中の改行は `<br/>` で表される）。"""
    return re.sub(r"[ \t]*[\r\n]+[ \t]*", "", text) if text else ""


def _render_children(el: ET.Element) -> str:
    parts = [_clean(el.text)]
    for child in el:
        parts.append(_render(child))
        parts.append(_clean(child.tail))
    return "".join(parts)


def _amended_document_name(group: ET.Element) -> str:
    """補正対象の書類名。属性から分かればそれを使い、無ければ書類コードから引く。"""
    contents = _find(group, "contents-of-amendment")
    if contents is not None:
        name = _AMENDED_DOCUMENTS.get(_attr(contents, "kind-of-document"))
        if name:
            return name
    code = _find_text(group, "document-code")
    return get_document_code_name(_middle_code(code)) or code


def _render_amendment_group(el: ET.Element) -> str:
    way = _find_text(el, "way-of-amendment")
    lines = [f"【手続補正{_attr(el, 'serial-number')}】"]
    document_name = _amended_document_name(el)
    if document_name:
        lines.append(f"【補正対象書類名】{document_name}")
    lines.append(f"【補正対象項目名】{_find_text(el, 'item-of-amendment')}")
    lines.append(f"【補正方法】{WAY_OF_AMENDMENT.get(way, way)}")
    contents = _find(el, "contents-of-amendment")
    if contents is not None:
        lines.append(f"【補正の内容】\n{_render_children(contents)}")
    return "\n".join(lines)


def _render(el: ET.Element) -> str:
    tag = _local(el.tag)
    if not tag:  # コメント・処理命令
        return ""
    if tag == "br":
        return "\n"
    if tag == "img":
        return f"［画像: {_attr(el, 'file') or '名称不明'}］"
    if tag in _REDACTED:
        return f"［{_REDACTED[tag]}は省略］"
    if tag == "pre":
        return f"\n{''.join(el.itertext())}\n"
    if tag == "amendment-group":
        return f"\n{_render_amendment_group(el)}\n"

    body = _render_children(el)
    if tag in _KEEP_TAGS:
        return f"<{tag}>{body}</{tag}>" if body else ""
    if tag in {"entry", "td", "th"}:
        return f"{body}\t"

    prefix = ""
    if tag in _HEADINGS:
        prefix = f"{_HEADINGS[tag]}\n"
    elif tag in _NUMBERED:
        prefix = f"【{_NUMBERED[tag]}{_attr(el, 'num')}】\n"
    elif tag == "invention-title":
        prefix = "【発明の名称】"
    elif tag == "p" and _attr(el, "num"):
        prefix = f"【{_attr(el, 'num')}】\n"
    return f"\n{prefix}{body}\n" if tag in _BLOCKS else body


def _tidy(text: str) -> str:
    text = re.sub(r"[ \t]+\n", "\n", text)
    return re.sub(r"\n{2,}", "\n", text).strip()


# --- 書類情報 ---


def _middle_code(document_code: str) -> str:
    """XMLの書類コード（"A"＋四法"1"＋中間コード。例 A1523）を中間コード（A523）にする。"""
    match = re.fullmatch(r"([A-Z])1([0-9]{2,})", document_code)
    return f"{match[1]}{match[2]}" if match else document_code


def _names(body: ET.Element, group: str, item: str) -> list[str]:
    container = _find(body, group)
    if container is None:
        return []
    names = [_find_text(e, "addressbook", "name") for e in container if _local(e.tag) == item]
    return [n for n in names if n]


def _to_int(value: str) -> int | None:
    return int(value) if value.isdecimal() else None


def _build_info(document_id: str, folder: str, root: ET.Element, body: ET.Element) -> dict:
    match = _FOLDER_RE.fullmatch(folder)
    code = match["code"] if match else _middle_code(_find_text(body, "document-code"))
    info = {
        "document_id": document_id,
        "documentCode": code,
        "documentCode_name": get_document_code_name(code),
        "documentNumber": match["number"] if match else "",
        "submissionDate": _find_text(body, "submission-date", "date"),
        "dispatchNumber": _find_text(body, "dispatch-number"),
        "applicants": _names(body, "applicants", "applicant"),
        "agents": _names(body, "agents", "agent"),
    }
    if _local(root.tag) == "pat-amnd":
        groups = _iter(body, "amendment-group")
        info["amendments"] = [
            {
                "document": _amended_document_name(g),
                "item": _find_text(g, "item-of-amendment"),
                "way": _find_text(g, "way-of-amendment"),
                "way_name": WAY_OF_AMENDMENT.get(_find_text(g, "way-of-amendment")),
            }
            for g in groups
        ]
        info["claimsIncrease"] = _to_int(_find_text(body, "num-claim-increase-amendment"))
        info["claimsDecrease"] = _to_int(_find_text(body, "num-claim-decrease-amendment"))
    return info


# --- 発送書類（拒絶理由通知書・特許査定・拒絶査定・補正の却下の決定） ---


def _flag(el: ET.Element | None) -> bool | None:
    return {"true": True, "false": False}.get(_attr(el, "true-or-false")) if el is not None else None


def _list_line(el: ET.Element) -> str:
    """一覧の1項目を1行にする。文章（p）を含む場合は改行・下線等を保つ。"""
    if _iter(el, "p"):
        parts = [_tidy(_render(child)) for child in el]
    else:
        parts = [text.strip() for text in el.itertext()]
    return " ".join(p for p in parts if p)


def _render_decision(el: ET.Element) -> str:
    """特許査定の査定固有部（final-decision-group）・参考情報（final-decision-memo）。"""
    lines: list[str] = []
    for child in el:
        tag = _local(child.tag)
        if tag == "final-decision-bibliog":  # 出願番号の再掲のみ
            continue
        if tag == "final-decision-body":
            lines.append(_render_decision(child))
        elif tag == "document-name":
            lines.append(f"【{''.join(child.itertext()).strip()}】")
        elif tag == "kind-of-application":
            lines.append(f"【出願種別】{''.join(child.itertext()).strip()}")
        elif tag in _DECISION_FLAGS:
            value = {True: "有", False: "無"}.get(_flag(child), "不明")
            lines.append(f"【{_DECISION_FLAGS[tag]}】{value}")
        elif tag in _DECISION_LISTS:
            items = [line for item in child if (line := _list_line(item))]
            if items:
                lines.append("\n".join([f"【{_DECISION_LISTS[tag]}】", *items]))
        else:
            lines.append(_render(child))
    return "\n".join(lines)


def _render_notice(body: ET.Element) -> str:
    parts: list[str] = []
    for child in body:
        tag = _local(child.tag)
        if tag in {"document-name", "bibliog-in-ntc-pat-exam", "kind-of-application"}:
            continue  # 一覧の項目として返す
        if tag == "footer-article":  # 決裁欄は返さず、教示文だけを残す
            sentence = _find(child, "administrative-appeal-sentence")
            parts.append(_render(sentence) if sentence is not None else "")
        elif tag in {"final-decision-group", "final-decision-memo"}:
            parts.append(f"\n{_render_decision(child)}\n")
        else:
            parts.append(_render(child))
    return _tidy("".join(parts))


def _parse_notice(document_id: str, number: str, body: ET.Element) -> tuple[dict, str]:
    match = re.search(r"-(a[0-9]+)$", _local(body.tag))
    code = match[1].upper() if match else ""
    bibliography = _find(body, "bibliog-in-ntc-pat-exam")
    if bibliography is None:
        bibliography = ET.Element("bibliog-in-ntc-pat-exam")
    addressees = [
        name
        for e in bibliography
        if _local(e.tag) == "addressed-to-person-group"
        and (name := _find_text(e, "addressbook", "name"))
    ]
    article_group = _find(bibliography, "article-group")
    info = {
        "document_id": document_id,
        "documentCode": code,
        "documentCode_name": _find_text(body, "document-name") or get_document_code_name(code),
        "documentNumber": number,
        "draftingDate": _find_text(bibliography, "drafting-date", "date"),
        "examiner": _find_text(bibliography, "draft-person-group", "name"),
        "addressees": addressees,
        "articles": [
            text
            for e in (article_group if article_group is not None else [])
            if (text := "".join(e.itertext()).strip())
        ],
        "reconsiderationBeforeAppeal": _flag(_find(body, "reconsideration-before-appeal")),
    }
    if code == "A01":
        info["inventionTitle"] = _find_text(bibliography, "invention-title")
        info["numberOfClaims"] = _to_int(_find_text(bibliography, "number-of-claim"))
    return info, _render_notice(body)


def _parse_document(document_id: str, folder: str, stem: str, raw: bytes) -> ParsedDocument:
    root, warnings = parse_xml(raw)
    images = sorted({posixpath.basename(_attr(e, "file")) for e in _iter(root, "img")} - {""})
    if _local(root.tag) == "notice-pat-exam":
        notice = next((c for c in root if _local(c.tag)), root)
        match = _NOTICE_FILE_RE.fullmatch(stem)
        info, text = _parse_notice(document_id, match["number"] if match else "", notice)
        info.update(textLength=len(text), images=images)
        return ParsedDocument(document_id=document_id, info=info, text=text, warnings=warnings)

    # ルート（pat-rspns / pat-amnd）直下の書類要素（response-a53 / amendment-a523 等）
    body = next((c for c in root if _local(c.tag)), root)
    if _find(body, "document-code") is None and _find(root, "document-code") is not None:
        body = root
    text = _tidy(
        "".join(_render(child) for child in body if _local(child.tag) not in _METADATA_TAGS)
    )
    info = _build_info(document_id, folder, root, body)
    info.update(textLength=len(text), images=images)
    return ParsedDocument(document_id=document_id, info=info, text=text, warnings=warnings)


# --- Zip ---


def open_zip(content: bytes) -> zipfile.ZipFile:
    try:
        archive = zipfile.ZipFile(io.BytesIO(content))
    except zipfile.BadZipFile as exc:
        raise DocumentZipError("取得したZipファイルが壊れています。") from exc
    if sum(info.file_size for info in archive.infolist()) > MAX_UNCOMPRESSED_BYTES:
        raise DocumentZipError("Zipの展開後のサイズが大きすぎるため処理できません。")
    return archive


def parse_document_zip(content: bytes) -> tuple[list[ParsedDocument], list[str]]:
    """Zip内の全XMLを解析し、提出日（発送書類は起案日）の順に返す。

    `document_id` は、申請書類ではフォルダ名の「中間コード_書類番号」（例 `A53_50800695453`）、
    発送書類ではファイル名の書類番号（例 `06108061091`）を使う。どちらの形にも合わず
    1フォルダにXMLが複数ある場合は、フォルダ名とファイル名をつなげる。解析できない書類があっても
    残りは返し、その旨を警告に含める。
    """
    documents: list[ParsedDocument] = []
    warnings: list[str] = []
    with open_zip(content) as archive:
        names = [i.filename for i in archive.infolist() if not i.is_dir()]
        xml_names = [n for n in names if n.lower().endswith(".xml")]
        for name in xml_names:
            directory = posixpath.dirname(name)
            folder = posixpath.basename(directory)
            stem = posixpath.splitext(posixpath.basename(name))[0]
            siblings = [n for n in xml_names if posixpath.dirname(n) == directory]
            if notice := _NOTICE_FILE_RE.fullmatch(stem):
                document_id = notice["number"]
            elif not folder:
                document_id = stem
            elif len(siblings) == 1:
                document_id = folder
            else:
                document_id = f"{folder}/{stem}"
            try:
                document = _parse_document(document_id, folder, stem, archive.read(name))
            except (ET.ParseError, ValueError, zipfile.BadZipFile) as exc:
                logger.warning("書類XMLを解析できませんでした: %s (%s)", name, exc)
                warnings.append(f"書類 {document_id} を解析できなかったため、一覧から除きました。")
                continue
            documents.append(document)
            warnings.extend(f"{document_id}：{w}" for w in document.warnings)
    documents.sort(
        key=lambda d: (
            d.info.get("submissionDate") or d.info.get("draftingDate") or "",
            d.document_id,
        )
    )
    return documents, warnings
