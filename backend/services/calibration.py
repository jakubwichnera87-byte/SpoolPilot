"""Protect measured inventory from training on another reel's usage."""
import json

from ..bambu_cloud import material_conflict


async def mixed_history(db, spool):
    rows = await db.execute_fetchall("""
        SELECT DISTINCT p.id, p.slot_breakdown_json FROM spool_usage_logs u JOIN prints p ON p.id=u.print_id
        WHERE u.spool_id=? AND (? IS NULL OR datetime(u.created_at)>=datetime(?)) AND u.grams_used>0
    """, (spool["id"], spool["last_weighed_at"], spool["last_weighed_at"]))
    for _, raw in rows:
        try:
            for part in json.loads(raw or "[]"):
                if int(part.get("spool_id") or part.get("history_spool_id") or 0) == spool["id"] and material_conflict(
                        part.get("filament_type"), spool["material"]):
                    return True
        except (ValueError,TypeError,AttributeError):
            return True
    return False
