"""設定（.env読み込み）。SPEC.md 9.1。"""

from __future__ import annotations

import os
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict

# SPEC.md 3.6：API毎の1日あたりアクセス上限（2026-03-02時点）
DEFAULT_DAILY_LIMITS: dict[str, int] = {
    "app_progress": 800,
    "app_progress_simple": 800,
    "divisional_app_info": 60,
    "priority_right_app_info": 60,
    "applicant_attorney": 400,
    "applicant_attorney_cd": 400,
    "case_number_reference": 100,
    "app_doc_cont_opinion_amendment": 200,
    "app_doc_cont_refusal_reason_decision": 200,
    "app_doc_cont_refusal_reason": 200,
    "cite_doc_info": 100,
    "registration_info": 400,
    "jpp_fixed_address": 400,
    "pct_national_phase_application_number": 400,
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    jpo_api_base_url: str = "https://ip-data.jpo.go.jp/api/patent/v1"
    jpo_token_url: str = ""
    jpo_username: str = ""
    jpo_password: str = ""

    mcp_host: str = "0.0.0.0"
    mcp_port: int = 8000
    mcp_auth_tokens: str = ""
    log_level: str = "INFO"

    quota_db_path: str = "/data/quota.db"
    #: Zip系API（1-8〜1-10）で取得した原本Zipの保存先
    files_dir: str = "/data/files"
    cache_ttl_hours: int = 24
    quota_warn_ratio: float = 0.1

    @property
    def mcp_auth_token_list(self) -> list[str]:
        return [t.strip() for t in self.mcp_auth_tokens.split(",") if t.strip()]

    def daily_limit(self, api_name: str) -> int:
        """`QUOTA_LIMIT_<API名大文字>` での上書きを優先する（SPEC.md 6.2）。"""
        override = os.environ.get(f"QUOTA_LIMIT_{api_name.upper()}")
        if override:
            return int(override)
        return DEFAULT_DAILY_LIMITS.get(api_name, 0)


@lru_cache
def get_settings() -> Settings:
    return Settings()
