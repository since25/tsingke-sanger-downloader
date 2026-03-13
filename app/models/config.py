from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class AppSettings(BaseModel):
    name: str = "tsingke-sanger-downloader"
    base_url: str = "https://www.tsingke.com.cn"
    timeout_seconds: float = 30.0
    verify_ssl: bool = True
    user_agent: str = "Mozilla/5.0"
    request_interval_seconds: float = 1.5


class AuthSettings(BaseModel):
    cookie: str = ""
    cookie_file: str = ""
    bearer_token: str = ""
    bearer_token_file: str = ""
    channel: str = "customer-ui"


class PathSettings(BaseModel):
    download_root: str = "data/downloads"
    extracted_root: str = "data/extracted"
    report_root: str = "data/reports"


class EditrSettings(BaseModel):
    root_dir: str = "/Users/wangyichuan/Desktop/wangcode/EditR"
    target_config: str = "editr_targets.yaml"
    batch_output_dirname: str = "editr_batch"
    runner_script: str = "scripts/run_editr_single.R"
    qc: dict[str, float | int] = Field(
        default_factory=lambda: {
            "fillibens_fail": 0.85,
            "fillibens_warn": 0.92,
            "critical_value_warn": 20.0,
            "critical_value_fail": 30.0,
            "filtered_bases_warn": 80,
            "filtered_bases_fail": 50,
            "flank_window_size": 20,
            "flank_purity_warn_threshold": 95.0,
            "flank_purity_fail_threshold": 90.0,
            "flank_purity_warn_fail_count": 3,
            "flank_purity_warn_count": 10,
            "flank_purity_fail_count": 16,
            "flank_purity_warn_ratio": 0.30,
            "flank_purity_fail_ratio": 0.45,
            "parallel_enabled": 1,
            "parallel_workers": 4,
        }
    )


class EndpointSettings(BaseModel):
    path: str
    method: Literal["GET", "POST"] = "GET"


class EndpointGroup(BaseModel):
    task_list: EndpointSettings
    task_detail: EndpointSettings
    download_prepare: EndpointSettings
    download_file: EndpointSettings


class DownloadSettings(BaseModel):
    strategy: Literal["direct", "meta_then_download", "polling"] = "meta_then_download"
    task_ids_param: str = "taskIds"
    detail_id_param: str = "id"
    list_page_param: str = "page"
    list_size_param: str = "size"
    detail_page_param: str = "page"
    detail_size_param: str = "size"
    detail_page_size: int = 100
    reaction_id_fields: list[str] = Field(
        default_factory=lambda: [
            "id",
            "workOrderId",
            "sequencingReactionWorkOrderId",
            "sequencingReactionId",
            "value.id",
            "value.workOrderId",
            "value.sequencingReactionWorkOrderId",
            "value.sequencingReactionId",
        ]
    )
    polling_enabled: bool = False
    polling_path: str = ""
    polling_status_field: str = "data.status"
    polling_ready_values: list[str] = Field(default_factory=lambda: ["ready", "success"])
    download_url_field: str = "data.url"
    download_token_field: str = "data.token"
    binary_response_types: list[str] = Field(default_factory=lambda: ["application/zip", "application/octet-stream"])


class Settings(BaseModel):
    app: AppSettings
    auth: AuthSettings
    paths: PathSettings
    editr: EditrSettings
    endpoints: EndpointGroup
    download: DownloadSettings
