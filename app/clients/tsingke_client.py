from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
import time
from typing import Any
from urllib.parse import urljoin

import httpx
from loguru import logger

from app.models.config import EndpointSettings, Settings
from app.models.task import TaskDetail, TaskSummary
from app.utils.dicts import get_by_dotted_path


class TsingkeClientError(RuntimeError):
    """Raised when the Tsingke client cannot complete a request."""


@dataclass(slots=True)
class PreparedDownload:
    url: str
    method: str = "GET"
    params: dict[str, Any] | None = None
    json_data: dict[str, Any] | None = None
    headers: dict[str, str] | None = None
    filename: str | None = None


class TsingkeClient:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._last_request_at: float | None = None
        self.client = httpx.Client(
            base_url=settings.app.base_url,
            timeout=settings.app.timeout_seconds,
            verify=settings.app.verify_ssl,
            headers=self._build_headers(settings),
            follow_redirects=True,
        )

    def close(self) -> None:
        self.client.close()

    def __enter__(self) -> "TsingkeClient":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def list_tasks(
        self,
        page: int = 1,
        page_size: int = 20,
        *,
        create_day_start: str = "",
        create_day_end: str = "",
    ) -> list[TaskSummary]:
        response = self._request(
            self.settings.endpoints.task_list,
            params={
                self.settings.download.list_page_param: max(page - 1, 0),
                self.settings.download.list_size_param: page_size,
                "no": "",
                "createDayStart": create_day_start,
                "createDayEnd": create_day_end,
                "endTimeStart": "",
                "endTimeEnd": "",
                "userWebOrderStatus": "",
                "customerId": self._customer_id_from_token(),
                "researchTeamId": "",
                "sort": "id,desc",
                "customerRemark": "",
                "resultDownloadStatus": "",
                "isSangerOrderType": 1,
            },
        )
        payload = self._as_json(response)
        items = self._extract_items(payload)
        return [TaskSummary.model_validate(self._normalize_task_summary(item)) for item in items]

    def get_task_detail(self, task_id: str) -> TaskDetail:
        response = self._request(
            self.settings.endpoints.task_detail,
            path_params={"task_id": task_id},
            params={
                self.settings.download.detail_page_param: 0,
                self.settings.download.detail_size_param: self.settings.download.detail_page_size,
                "demoName": "",
                "primerName": "",
                "officialDownloadResultFlag": "",
                "firstResultUploadTimeStart": "",
                "firstResultUploadTimeEnd": "",
                "sort": ["demo.id,asc", "id,asc"],
            },
        )
        payload = self._as_json(response)
        detail_payload = self._extract_detail(task_id, payload)
        return TaskDetail.model_validate(detail_payload)

    def prepare_download(self, task_id: str) -> PreparedDownload:
        strategy = self.settings.download.strategy
        if strategy == "direct":
            return self._prepare_direct_download(task_id)
        if strategy == "meta_then_download":
            return self._prepare_meta_download(task_id)
        if strategy == "polling":
            return self._prepare_polling_download(task_id)
        raise TsingkeClientError(f"Unsupported download strategy: {strategy}")

    def download_to_path(self, prepared: PreparedDownload, destination: Path) -> Path:
        logger.info("Downloading result archive to {}", destination)
        destination.parent.mkdir(parents=True, exist_ok=True)
        self._respect_request_interval()
        with self.client.stream(
            prepared.method,
            prepared.url,
            params=prepared.params,
            json=prepared.json_data,
            headers=prepared.headers,
        ) as response:
            response.raise_for_status()
            with destination.open("wb") as handle:
                for chunk in response.iter_bytes():
                    handle.write(chunk)
        return destination

    def _prepare_direct_download(self, task_id: str) -> PreparedDownload:
        detail = self.get_task_detail(task_id)
        reaction_ids = self.extract_reaction_ids(detail.samples)
        if not reaction_ids:
            raise TsingkeClientError(f"No downloadable reaction IDs found for task {task_id}.")
        endpoint = self.settings.endpoints.download_file
        url = self._resolve_url(endpoint.path.format(task_id=task_id))
        return PreparedDownload(
            url=url,
            method=endpoint.method,
            json_data=reaction_ids,
            headers={
                "Content-Type": "application/json;charset=UTF-8",
                "Origin": self.settings.app.base_url,
            },
            filename=f"{task_id}.zip",
        )

    def _prepare_meta_download(self, task_id: str) -> PreparedDownload:
        response = self._request(
            self.settings.endpoints.download_prepare,
            path_params={"task_id": task_id},
            json_data={self.settings.download.task_ids_param: [task_id]},
        )
        payload = self._as_json(response)
        download_url = get_by_dotted_path(payload, self.settings.download.download_url_field)
        if not download_url:
            content_type = response.headers.get("content-type", "")
            if self._is_binary_response(content_type):
                url = self._resolve_url(self.settings.endpoints.download_prepare.path.format(task_id=task_id))
                return PreparedDownload(url=url, method=self.settings.endpoints.download_prepare.method, json_data={self.settings.download.task_ids_param: [task_id]}, filename=f"{task_id}.zip")
            raise TsingkeClientError("Download metadata response did not include a download URL.")
        url = self._resolve_url(str(download_url))
        token = get_by_dotted_path(payload, self.settings.download.download_token_field)
        headers = {"X-Download-Token": str(token)} if token else None
        return PreparedDownload(url=url, headers=headers, filename=f"{task_id}.zip")

    def _prepare_polling_download(self, task_id: str) -> PreparedDownload:
        prepared = self._prepare_meta_download(task_id)
        polling_path = self.settings.download.polling_path
        if not polling_path:
            raise TsingkeClientError("Polling strategy configured without polling_path.")
        for _ in range(20):
            self._respect_request_interval()
            response = self.client.get(
                self._resolve_url(polling_path.format(task_id=task_id)),
                params={self.settings.download.detail_id_param: task_id},
            )
            response.raise_for_status()
            payload = self._as_json(response)
            status = get_by_dotted_path(payload, self.settings.download.polling_status_field)
            if status in self.settings.download.polling_ready_values:
                break
        return prepared

    def _request(
        self,
        endpoint: EndpointSettings,
        *,
        path_params: Mapping[str, Any] | None = None,
        params: Mapping[str, Any] | None = None,
        json_data: Mapping[str, Any] | None = None,
    ) -> httpx.Response:
        path = endpoint.path.format(**(path_params or {}))
        url = self._resolve_url(path)
        logger.debug("Requesting {} {}", endpoint.method, url)
        self._respect_request_interval()
        response = self.client.request(endpoint.method, url, params=params, json=json_data)
        response.raise_for_status()
        return response

    def _respect_request_interval(self) -> None:
        interval = max(float(self.settings.app.request_interval_seconds), 0.0)
        if interval <= 0:
            self._last_request_at = time.monotonic()
            return
        now = time.monotonic()
        if self._last_request_at is not None:
            elapsed = now - self._last_request_at
            if elapsed < interval:
                sleep_seconds = interval - elapsed
                logger.debug("Throttling requests for {:.2f}s", sleep_seconds)
                time.sleep(sleep_seconds)
        self._last_request_at = time.monotonic()

    @staticmethod
    def _build_headers(settings: Settings) -> dict[str, str]:
        cookie = settings.auth.cookie.strip()
        if not cookie and settings.auth.cookie_file:
            cookie = Path(settings.auth.cookie_file).read_text(encoding="utf-8").strip()
        bearer_token = settings.auth.bearer_token.strip()
        if not bearer_token and settings.auth.bearer_token_file:
            bearer_token = Path(settings.auth.bearer_token_file).read_text(encoding="utf-8").strip()
        if not cookie:
            raise TsingkeClientError("Cookie is required. Set auth.cookie or auth.cookie_file in config.")
        if not bearer_token:
            raise TsingkeClientError("Bearer token is required. Set auth.bearer_token or auth.bearer_token_file in config.")
        headers = {
            "User-Agent": settings.app.user_agent,
            "Accept": "application/json, text/plain, */*",
            "Authorization": f"Bearer {bearer_token}",
            "Channel": settings.auth.channel,
            "Referer": urljoin(settings.app.base_url, "/user/sanger"),
        }
        headers["Cookie"] = cookie
        return headers

    @staticmethod
    def _as_json(response: httpx.Response) -> dict[str, Any]:
        try:
            return response.json()
        except ValueError as exc:
            raise TsingkeClientError("Expected JSON response but received non-JSON content.") from exc

    @staticmethod
    def _extract_items(payload: dict[str, Any]) -> list[dict[str, Any]]:
        candidates = (
            payload.get("data"),
            payload.get("rows"),
            payload.get("list"),
            payload.get("items"),
        )
        for candidate in candidates:
            if isinstance(candidate, list):
                return [item for item in candidate if isinstance(item, dict)]
            if isinstance(candidate, dict):
                for key in ("rows", "list", "items", "records"):
                    nested = candidate.get(key)
                    if isinstance(nested, list):
                        return [item for item in nested if isinstance(item, dict)]
        raise TsingkeClientError("Unable to extract task list from response payload.")

    @staticmethod
    def _extract_detail(task_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        items = TsingkeClient._extract_items(payload)
        detail: dict[str, Any] = {
            "task_id": task_id,
            "name": f"sequencing-order-{task_id}",
            "status": str(payload.get("status") or payload.get("code") or ""),
            "samples": items,
            "attachments": [],
            "page": payload.get("number") if isinstance(payload.get("number"), int) else payload.get("page"),
            "size": payload.get("size"),
            "raw_payload": payload,
        }
        return detail
        raise TsingkeClientError("Unable to extract task detail from response payload.")

    @staticmethod
    def _normalize_task_summary(item: dict[str, Any]) -> dict[str, Any]:
        value = item.get("value")
        if not isinstance(value, dict):
            return item
        normalized = dict(item)
        normalized.update(value)
        normalized["task_id"] = str(value.get("id", normalized.get("task_id", "")))
        normalized["name"] = str(value.get("no") or normalized.get("name") or "")
        normalized["status"] = str(value.get("userWebOrderStatus") or value.get("status") or normalized.get("status") or "")
        created_at = value.get("createTime") or normalized.get("created_at")
        normalized["created_at"] = str(created_at) if created_at is not None else None
        return normalized

    def _resolve_url(self, path_or_url: str) -> str:
        if path_or_url.startswith("http://") or path_or_url.startswith("https://"):
            return path_or_url
        return urljoin(f"{self.settings.app.base_url}/", path_or_url.lstrip("/"))

    def _is_binary_response(self, content_type: str) -> bool:
        return any(token in content_type for token in self.settings.download.binary_response_types)

    def extract_reaction_ids(self, items: list[dict[str, Any]]) -> list[int]:
        ids: list[int] = []
        for item in items:
            if not isinstance(item, dict):
                continue
            for field in self.settings.download.reaction_id_fields:
                value = get_by_dotted_path(item, field) if "." in field else item.get(field)
                if value is None:
                    continue
                try:
                    normalized = int(value)
                except (TypeError, ValueError):
                    continue
                if normalized not in ids:
                    ids.append(normalized)
                break
        return ids

    def extract_reaction_primers(self, items: list[dict[str, Any]]) -> list[dict[str, str]]:
        mappings: list[dict[str, str]] = []
        for item in items:
            if not isinstance(item, dict):
                continue
            payload = item.get("value", item)
            if not isinstance(payload, dict):
                continue
            reaction_id = payload.get("id")
            primer = payload.get("primer")
            demo = payload.get("demo")
            if not isinstance(primer, dict):
                continue
            primer_name = primer.get("name")
            if not primer_name:
                continue
            record = {
                "reaction_id": str(reaction_id) if reaction_id is not None else "",
                "reaction_no": str(payload.get("no") or ""),
                "sample_name": str(demo.get("name") if isinstance(demo, dict) and demo.get("name") is not None else ""),
                "primer_name": str(primer_name),
                "last_no": str(payload.get("lastNo") or ""),
            }
            primer_sequence = primer.get("sequence")
            if primer_sequence:
                record["primer_sequence"] = str(primer_sequence)
            mappings.append(record)
        return mappings

    def _customer_id_from_token(self) -> str:
        token = self.settings.auth.bearer_token.strip()
        if not token and self.settings.auth.bearer_token_file:
            token = Path(self.settings.auth.bearer_token_file).read_text(encoding="utf-8").strip()
        if not token:
            return ""
        parts = token.split(".")
        if len(parts) != 3:
            return ""
        import base64
        import json

        payload = parts[1]
        payload += "=" * (-len(payload) % 4)
        try:
            decoded = base64.urlsafe_b64decode(payload.encode("utf-8"))
            data = json.loads(decoded.decode("utf-8"))
        except Exception:
            return ""
        customer_id = data.get("user_id")
        return str(customer_id) if customer_id is not None else ""
