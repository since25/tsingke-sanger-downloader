from __future__ import annotations

from datetime import date, timedelta

from app.clients.tsingke_client import TsingkeClient
from app.models.config import Settings
from app.models.task import TaskDetail, TaskSummary


class TaskService:
    def __init__(self, client: TsingkeClient) -> None:
        self.client = client

    @classmethod
    def from_settings(cls, settings: Settings) -> "TaskService":
        return cls(TsingkeClient(settings))

    def close(self) -> None:
        self.client.close()

    def list_tasks(
        self,
        page: int = 1,
        page_size: int = 20,
        *,
        create_day_start: str = "",
        create_day_end: str = "",
    ) -> list[TaskSummary]:
        return self.client.list_tasks(
            page=page,
            page_size=page_size,
            create_day_start=create_day_start,
            create_day_end=create_day_end,
        )

    def get_task_detail(self, task_id: str) -> TaskDetail:
        return self.client.get_task_detail(task_id)

    def list_tasks_for_month(self, month: str, page_size: int = 100) -> list[TaskSummary]:
        month_start = date.fromisoformat(f"{month}-01")
        next_month = (month_start.replace(day=28) + timedelta(days=4)).replace(day=1)
        month_end = next_month - timedelta(days=1)

        page = 1
        all_tasks: list[TaskSummary] = []
        while True:
            tasks = self.list_tasks(
                page=page,
                page_size=page_size,
                create_day_start=month_start.isoformat(),
                create_day_end=month_end.isoformat(),
            )
            if not tasks:
                break
            all_tasks.extend(tasks)
            if len(tasks) < page_size:
                break
            page += 1
        return all_tasks
