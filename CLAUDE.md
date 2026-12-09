# jpo-patent-mcp
- 仕様は docs/SPEC.md に従う。仕様と食い違う判断をしたら docs/DECISIONS.md に記録する。
- 特許庁APIへの実リクエストはアクセス回数を消費するため、アクセス回数が多くなる場合は必ず事前に確認を取ること。
- テストでは実APIを呼ばず、respx でモックする。
- .env はコミットしない。.env.sampleを作成する
