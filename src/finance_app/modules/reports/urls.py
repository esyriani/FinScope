"""URL builders for the Reports feature."""

from typing import Any
from urllib.parse import urlencode

from flask import url_for

from finance_app.core.urls import QueryStringArgs, build_app_url, build_query_url, clean_query


def build_reports_url(
    endpoint: str = "reports.overview",
    route_values: dict[str, Any] | None = None,
    **params: object,
) -> str:
    """Build a Reports URL with blank query values removed."""
    if not route_values:
        return build_app_url(endpoint, **params)

    query = urlencode(clean_query(params), doseq=True)
    return url_for(endpoint, **route_values) + (f"?{query}" if query else "")


def reports_url(
    args: QueryStringArgs,
    endpoint: str = "reports.overview",
    route_values: dict[str, Any] | None = None,
    **overrides: object,
) -> str:
    """Build a Reports URL that preserves current query parameters."""
    return build_query_url(args, endpoint, route_values, **overrides)
