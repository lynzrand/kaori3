from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
from typing import Any, Optional, cast

from notion_client import Client
from notion_client.errors import APIResponseError

STORAGE_TITLE_PROP = "Name"


class NotionConfigError(RuntimeError):
    """Raised when required Notion configuration is missing."""


class BoxNotFoundError(RuntimeError):
    """Raised when the requested storage box cannot be resolved."""


class NotionOperationError(RuntimeError):
    """Raised when Notion API operations fail."""


@dataclass(frozen=True)
class NotionConfig:
    api_key: str
    storage_database: str
    items_database: str
    box_property: str
    title_property: str


def _parse_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        return values
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            if "=" not in stripped:
                continue
            key, val = stripped.split("=", 1)
            values[key.strip()] = val.strip()
    return values


def load_notion_config(env_file: Optional[Path] = None) -> NotionConfig:
    """Load Notion credentials from environment variables or .env.local."""
    if env_file is None:
        env_file = Path(__file__).resolve().parents[1] / ".env.local"
    env_values = _parse_env_file(env_file)

    def _require(key: str) -> str:
        value = os.environ.get(key) or env_values.get(key)
        if not value:
            raise NotionConfigError(
                f"Missing {key}; set env var or add it to {env_file}"
            )
        return value

    return NotionConfig(
        api_key=_require("NOTION_API_KEY"),
        storage_database=_require("NOTION_STORAGE_DATASOURCE"),
        items_database=_require("NOTION_ITEMS_DATASOURCE"),
        box_property=_require("NOTION_BOX_PROP"),
        title_property=_require("NOTION_TITLE_PROP"),
    )


def short_page_id(page_id: str) -> str:
    """Return a compact, human-readable identifier for a Notion page (suffix)."""
    clean = page_id.replace("-", "")
    return clean[-8:].upper()


def page_url(page_id: str) -> str:
    """Return the canonical URL for a Notion page."""
    clean = page_id.replace("-", "")
    return f"https://www.notion.so/{clean}"


class NotionManager:
    """Thin wrapper around the Notion client for the workflow needs."""

    def __init__(self, config: NotionConfig):
        self._client = Client(auth=config.api_key)
        self._config = config

    def _extract_title(self, properties: dict[str, Any]) -> Optional[str]:
        prop = properties.get(self._config.title_property)
        if not prop or prop.get("type") != "title":
            return None
        title_items = prop.get("title", [])
        if not title_items:
            return None
        first = title_items[0]
        text = first.get("plain_text") or first.get("text", {}).get("content")
        return cast(Optional[str], text)

    def resolve_box(self, title: str) -> str:
        """Return the Notion page ID for a box with the given title."""
        try:
            response = cast(
                dict[str, Any],
                self._client.data_sources.query(
                    data_source_id=self._config.storage_database,
                    filter={
                        "property": self._config.title_property,
                        "title": {"equals": title},
                    },
                    page_size=1,
                ),
            )
        except APIResponseError as exc:
            raise NotionOperationError(f"Failed to query boxes: {exc}") from exc

        results = response.get("results", [])
        if not results:
            raise BoxNotFoundError(f"No box found with title '{title}'")

        page = results[0]
        page_id = page.get("id")
        if not page_id:
            raise NotionOperationError(
                f"Box '{title}' is missing an id in Notion response."
            )
        return page_id

    def list_items(self) -> list[tuple[str, str]]:
        """Return (title, page_id) for every item in the items data source."""
        results: list[tuple[str, str]] = []
        start_cursor: Optional[str] = None
        while True:
            try:
                response = cast(
                    dict[str, Any],
                    self._client.data_sources.query(
                        data_source_id=self._config.items_database,
                        start_cursor=start_cursor,
                    ),
                )
            except APIResponseError as exc:
                raise NotionOperationError(f"Failed to list items: {exc}") from exc

            for row in response.get("results", []):
                page_id = cast(Optional[str], row.get("id"))
                props = cast(dict[str, Any], row.get("properties", {}))
                title = self._extract_title(props)
                if page_id and title:
                    results.append((title, page_id))

            if not response.get("has_more"):
                break
            start_cursor = cast(Optional[str], response.get("next_cursor"))
            if not start_cursor:
                break

        return results

    def create_item(self, name: str, box_page_id: Optional[str]) -> str:
        """Create a new Notion page for an item and return its page ID."""
        properties: dict[str, object] = {
            self._config.title_property: {"title": [{"text": {"content": name}}]},
        }
        if box_page_id:
            properties[self._config.box_property] = {"relation": [{"id": box_page_id}]}

        try:
            page = cast(
                dict[str, Any],
                self._client.pages.create(
                    parent={"data_source_id": self._config.items_database},
                    properties=properties,
                ),
            )
        except APIResponseError as exc:
            raise NotionOperationError(f"Failed to create item page: {exc}") from exc

        page_id = page.get("id")
        if not page_id:
            raise NotionOperationError("Notion response did not include a page id.")
        return page_id
