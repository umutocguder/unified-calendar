# Created by 11Hopem
# Copyright (c) 2026 11Hopem. All rights reserved.
# Licensed under the 11Hopem Proprietary License.

import datetime
import json
import os
import re
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional

FIREBASE_ECOSYSTEM_CONFIG = {
    "project_id": "hopem-software-cloud",
    "project_number": "691994382715",
    "app_id": "1:691994382715:web:11hopem-unified-calendar",
    "api_key": os.getenv("FIREBASE_API_KEY", "AIzaSyA4Q68qVv5Z3s-HopemDefaultKey"),
    "account": "umutocgdr@gmail.com",
    "firestore_base_url": "https://firestore.googleapis.com/v1/projects/hopem-software-cloud/databases/(default)/documents",
}

SENSITIVE_KEY_PATTERNS = [
    re.compile(r"pass(word)?", re.IGNORECASE),
    re.compile(r"token", re.IGNORECASE),
    re.compile(r"secret", re.IGNORECASE),
    re.compile(r"auth(orization)?", re.IGNORECASE),
    re.compile(r"api[_-]?key", re.IGNORECASE),
    re.compile(r"card[_-]?number", re.IGNORECASE),
    re.compile(r"credit[_-]?card", re.IGNORECASE),
    re.compile(r"cvv", re.IGNORECASE),
    re.compile(r"pin", re.IGNORECASE),
    re.compile(r"tckn", re.IGNORECASE),
]

TCKN_REGEX = re.compile(r"\b[1-9]\d{10}\b")
CREDIT_CARD_REGEX = re.compile(r"\b(?:\d{4}[ -]?){3}\d{4}\b")
BEARER_REGEX = re.compile(r"Bearer\s+[A-Za-z0-9\-._~+/]+=*", re.IGNORECASE)
PHONE_REGEX = re.compile(r"(?:\+90|0)?5\d{9}")


def scrub_sensitive_data(value: Any) -> Any:
    """Recursively mask sensitive keys and patterns in telemetry payloads."""
    if value is None:
        return None

    if isinstance(value, str):
        cleaned = BEARER_REGEX.sub("Bearer ***REDACTED***", value)
        cleaned = CREDIT_CARD_REGEX.sub("***CARD_REDACTED***", cleaned)
        cleaned = TCKN_REGEX.sub("***TCKN_REDACTED***", cleaned)
        cleaned = PHONE_REGEX.sub("***PHONE_REDACTED***", cleaned)
        return cleaned

    if isinstance(value, list):
        return [scrub_sensitive_data(item) for item in value]

    if isinstance(value, dict):
        scrubbed: Dict[str, Any] = {}
        for key, item_val in value.items():
            key_str = str(key)
            if any(pattern.search(key_str) for pattern in SENSITIVE_KEY_PATTERNS):
                scrubbed[key_str] = "***REDACTED***"
            else:
                scrubbed[key_str] = scrub_sensitive_data(item_val)
        return scrubbed

    return value


def to_firestore_fields(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Convert a flat dictionary into Cloud Firestore REST API field objects."""
    fields: Dict[str, Any] = {}
    if not isinstance(payload, dict):
        return fields

    for key, val in payload.items():
        if val is None:
            fields[key] = {"nullValue": None}
        elif isinstance(val, bool):
            fields[key] = {"booleanValue": val}
        elif isinstance(val, int):
            fields[key] = {"integerValue": str(val)}
        elif isinstance(val, float):
            fields[key] = {"doubleValue": val}
        elif isinstance(val, str):
            fields[key] = {"stringValue": val[:1000]}
        elif isinstance(val, (dict, list)):
            try:
                fields[key] = {"stringValue": json.dumps(val, ensure_ascii=False)[:1000]}
            except Exception:
                fields[key] = {"stringValue": "[Unserializable]"}
        else:
            fields[key] = {"stringValue": str(val)[:1000]}
    return fields


class TelemetryLogger:
    """Non-blocking Cloud Firestore REST telemetry and local JSONL logger."""

    def __init__(
        self,
        app_name: str = "unified-calendar",
        app_version: str = "1.1.0",
        log_dir: Optional[Path] = None,
        cloud_enabled: Optional[bool] = None,
    ):
        self.app_name = app_name
        self.app_version = app_version
        self.project_id = FIREBASE_ECOSYSTEM_CONFIG["project_id"]
        self.api_key = FIREBASE_ECOSYSTEM_CONFIG["api_key"]
        self.firestore_base_url = FIREBASE_ECOSYSTEM_CONFIG["firestore_base_url"]
        if cloud_enabled is None:
            self.cloud_enabled = os.getenv("UNIFIED_CALENDAR_TELEMETRY_ENABLED", "1") != "0"
        else:
            self.cloud_enabled = cloud_enabled
        self.in_memory_buffer: List[Dict[str, Any]] = []
        self.offline_queue: List[Dict[str, Any]] = []
        self.max_buffer = 100
        self.max_offline_queue = 50

        if log_dir is None:
            base_dir = Path(__file__).resolve().parent.parent
            self.log_dir = base_dir / "logs"
        else:
            self.log_dir = Path(log_dir)

        self.log_file: Optional[Path] = None
        try:
            self.log_dir.mkdir(parents=True, exist_ok=True)
            self.log_file = self.log_dir / f"{self.app_name}_telemetry.jsonl"
        except Exception:
            self.log_file = None

    def log(
        self,
        level: str,
        message: str,
        context: Optional[Dict[str, Any]] = None,
        target_collection: str = "app_logs",
    ) -> Optional[Dict[str, Any]]:
        """Persist a structured, scrubbed telemetry entry locally and to Firestore."""
        try:
            scrubbed_context = scrub_sensitive_data(context or {})
            scrubbed_message = scrub_sensitive_data("" if message is None else str(message))

            entry = {
                "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                "level": str(level).upper() if level else "INFO",
                "app_name": self.app_name,
                "app_version": self.app_version,
                "project_id": self.project_id,
                "target_collection": target_collection,
                "message": scrubbed_message,
                "context": scrubbed_context,
            }

            self.in_memory_buffer.append(entry)
            if len(self.in_memory_buffer) > self.max_buffer:
                self.in_memory_buffer.pop(0)

            if self.log_file:
                try:
                    with open(self.log_file, "a", encoding="utf-8") as handle:
                        handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
                except Exception:
                    pass

            if self.cloud_enabled:
                self._dispatch_to_cloud(entry, target_collection)

            return entry
        except Exception:
            return None

    def info(self, msg: str, ctx: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
        return self.log("INFO", msg, ctx, "app_logs")

    def warn(self, msg: str, ctx: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
        return self.log("WARN", msg, ctx, "app_logs")

    def error(self, msg: str, ctx: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
        return self.log("ERROR", msg, ctx, "app_logs")

    def telemetry(self, event: str, ctx: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
        return self.log("TELEMETRY", event, ctx, "telemetry_logs")

    def _dispatch_to_cloud(self, entry: Dict[str, Any], collection: str = "app_logs") -> None:
        if not self.api_key:
            return

        firestore_url = f"{self.firestore_base_url}/{collection}?key={self.api_key}"
        payload = {
            "fields": to_firestore_fields(
                {
                    "event": f"{collection.upper()}_{entry['level']}",
                    "timestamp": entry["timestamp"],
                    "projectId": entry["project_id"],
                    "appId": FIREBASE_ECOSYSTEM_CONFIG.get("app_id", ""),
                    "appName": entry["app_name"],
                    "appVersion": entry["app_version"],
                    "logLevel": entry["level"],
                    "message": entry["message"],
                    "context": entry["context"],
                }
            )
        }

        try:
            req = urllib.request.Request(
                firestore_url,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=1.5):
                pass
        except Exception:
            self.offline_queue.append({"url": firestore_url, "payload": payload})
            if len(self.offline_queue) > self.max_offline_queue:
                self.offline_queue.pop(0)
