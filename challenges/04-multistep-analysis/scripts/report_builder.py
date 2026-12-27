#!/usr/bin/env python3
"""report_builder.py — build the report from results, with every number traceable.

Numbers are never typed into the report text by hand.  A step registers a value
(`Numbers.add(key, value, fmt, source)`) and the template refers to it as
`{{key}}`; rendering replaces the placeholder and records where the value came
from.  `verify_report_numbers()` then checks that every registered value appears
in the rendered report in the exact form that was registered.
"""
from __future__ import annotations

import re
from typing import Any


class Numbers:
    """Registry of every number that is allowed to appear in the report."""

    def __init__(self):
        self.items: list[dict] = []
        self._by_key: dict[str, dict] = {}

    def add(self, key: str, value, fmt: str = "{:.3f}", source: str = "",
            label: str = "") -> str:
        if fmt == "raw":
            text = "NA" if value is None else str(value)
        elif isinstance(value, float) and fmt == "{:.3f}":
            text = f"{value:.3g}" if abs(value) < 1e-3 and value != 0 else f"{value:.3f}"
        elif value is None:
            text = "NA"
        elif isinstance(value, float):
            text = fmt.format(value)
        elif isinstance(value, int):
            text = str(value)
        else:
            text = str(value)
        item = {"key": key, "value": value, "text": text, "format": fmt,
                "source": source, "label": label}
        self.items.append(item)
        self._by_key[key] = item
        return text

    def text(self, key: str) -> str:
        return self._by_key[key]["text"]

    def value(self, key: str):
        return self._by_key[key]["value"]

    def render(self, template: str) -> str:
        def repl(m):
            k = m.group(1)
            if k in self._by_key:
                return self._by_key[k]["text"]
            raise KeyError(f"report placeholder has no registered number: {k}")
        return re.sub(r"\{\{([a-zA-Z0-9_]+)\}\}", repl, template)

    def index(self) -> list[dict]:
        return [{"key": i["key"], "value": i["value"], "text": i["text"],
                 "source": i["source"], "label": i["label"]} for i in self.items]


def ledger_table(ledger: list[dict]) -> str:
    """Markdown table of the cleaning/step ledger (rows in -> out, rules applied)."""
    rows = ["| 步骤 | 状态 | 行数(前) | 行数(后) | 去掉 | 规则 |",
            "|-|-|-|-|-|-|"]
    for s in ledger:
        rules = "; ".join(s.get("rules") or []) or "—"
        fmt = lambda v: "—" if v is None else v
        rows.append(f"| {s['step']} | {s['status']} | {fmt(s.get('rows_in'))} | "
                    f"{fmt(s.get('rows_out'))} | {fmt(s.get('rows_dropped'))} | {rules} |")
    return "\n".join(rows)


def results_table(comparisons: list[dict]) -> str:
    """Markdown table of the group comparisons, read straight from the results."""
    rows = ["| 变量 | 检验 | 统计量 | p | 效应量 | 事后校正 |", "|-|-|-|-|-|-|"]
    for c in comparisons:
        if c.get("status") == "skipped_group_constant":
            rows.append(f"| {c['outcome']} | 跳过 | — | — | — | 组内恒定（查表字段），不检验 |")
            continue
        t = c.get("test") or {}
        es = c.get("effect_size") or {}
        stat = "—"
        if t.get("F") is not None:
            stat = f"F({t.get('df1')}, {t.get('df2')}) = {t['F']}"
        elif t.get("H") is not None:
            stat = f"H({t.get('df')}) = {t['H']}"
        es_txt = "—"
        if es.get("eta_squared") is not None:
            es_txt = f"η² = {es['eta_squared']}"
        elif es.get("epsilon_squared") is not None:
            es_txt = f"ε² = {es['epsilon_squared']}"
        rows.append(f"| {c['outcome']} | {c.get('chosen_test') or '—'} | {stat} | "
                    f"{t.get('p', '—')} | {es_txt} | {c.get('p_after_family_correction', '—')} |")
    return "\n".join(rows)


def descriptive_table(descriptive: dict, limit: int = 8) -> str:
    rows = ["| 变量 | n | 缺失 | 均值 | 标准差 | 中位数 | Q1–Q3 |", "|-|-|-|-|-|-|-|"]
    for i, (col, d) in enumerate(descriptive.get("overall", {}).items()):
        if i >= limit:
            break
        rows.append(f"| {col} | {d.get('n')} | {d.get('n_missing')} | {d.get('mean')} | "
                    f"{d.get('sd')} | {d.get('median')} | {d.get('q1')}–{d.get('q3')} |")
    return "\n".join(rows)


def figure_block(figures: list[dict]) -> str:
    out = []
    for f in figures:
        files = ", ".join(f"`{x['file']}`" for x in f.get("files", []))
        out.append(f"**{f['id']}**（{f['kind']}，{files}）\n\n{f.get('caption', '')}\n")
    return "\n".join(out)


def number_index_table(items: list[dict]) -> str:
    rows = ["| 数字 | 值 | 来源（result.json 路径） |", "|-|-|-|"]
    for it in items:
        rows.append(f"| `{it['key']}` | {it['text']} | `{it['source']}` |")
    return "\n".join(rows)


INDEX_MARKER = "## 10. 数字索引"


def verify_report_numbers(report_text: str, items: list[dict]) -> dict:
    """Every registered number must appear in the narrative body of the report.

    The number-index appendix repeats every value by construction, so it is cut
    off before checking; otherwise the check would pass trivially.
    """
    body = report_text.split(INDEX_MARKER)[0] if INDEX_MARKER in report_text else report_text
    missing = [it["key"] for it in items if it["text"] not in body]
    return {"ok": not missing, "n_numbers": len(items), "missing": missing,
            "checked_against": "report body (index appendix excluded)"}
