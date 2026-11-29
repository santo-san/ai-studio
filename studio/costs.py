"""Ringkasan biaya untuk CLI, notifikasi harian (M5), dan dashboard (M6)."""

from __future__ import annotations

from .db import DB


def daily_report(db: DB, days: int = 1, budget_usd: float | None = None, idr_per_usd: float = 16500) -> str:
    rows = db.cost_summary(days)
    if not rows:
        return "Belum ada biaya tercatat."
    lines = []
    for day in sorted({r["day"] for r in rows}, reverse=True):
        day_rows = [r for r in rows if r["day"] == day]
        total = sum(r["usd"] for r in day_rows)
        head = f"{day}: ${total:.3f} (~Rp{total * idr_per_usd:,.0f})".replace(",", ".")
        if budget_usd:
            head += f" dari anggaran ${budget_usd:.2f}"
        lines.append(head)
        for r in day_rows:
            lines.append(f"  - {r['provider']}/{r['model'] or '-'}: {r['calls']} panggilan, "
                         f"{r['input_tokens'] or 0} in / {r['output_tokens'] or 0} out token, ${r['usd']:.4f}")
    return "\n".join(lines)
