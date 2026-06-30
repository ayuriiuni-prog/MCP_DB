from __future__ import annotations

from collections import defaultdict

from mcp_db.analyzer.join_conditions import is_valid_join_condition, parse_equality_columns
from mcp_db.analyzer.names import canonical_key, is_temp_table_qualified
from mcp_db.store.models import TableRelationship


def bridge_temp_table_relationships(
    relationships: list[TableRelationship],
    *,
    seed_keys: set[str] | None = None,
) -> list[TableRelationship]:
    """Emit P1-P2 edges when both permanent tables join the same temp table on one column."""
    by_temp: dict[str, list[tuple[str, str]]] = defaultdict(list)
    existing: set[tuple[str, str, str]] = set()

    for rel in relationships:
        left_temp = is_temp_table_qualified(rel.left_qualified)
        right_temp = is_temp_table_qualified(rel.right_qualified)
        if left_temp == right_temp:
            continue
        if not is_valid_join_condition(rel.condition_text):
            continue
        left_cols, right_cols = parse_equality_columns(rel.condition_text or "")
        if not left_cols or not right_cols:
            continue
        for left_col, right_col in zip(left_cols, right_cols):
            if left_col.casefold() != right_col.casefold():
                continue
            if left_temp:
                permanent, temp = rel.right_qualified, rel.left_qualified
            else:
                permanent, temp = rel.left_qualified, rel.right_qualified
            if is_temp_table_qualified(permanent):
                continue
            by_temp[canonical_key(temp)].append((permanent, left_col))

    for rel in relationships:
        if is_temp_table_qualified(rel.left_qualified) or is_temp_table_qualified(
            rel.right_qualified
        ):
            continue
        left_cols, right_cols = parse_equality_columns(rel.condition_text or "")
        if not left_cols or not right_cols:
            continue
        left_key = canonical_key(rel.left_qualified)
        right_key = canonical_key(rel.right_qualified)
        ordered = (left_key, right_key) if left_key <= right_key else (right_key, left_key)
        existing.add((ordered[0], ordered[1], left_cols[0].casefold()))

    bridges: list[TableRelationship] = []
    for entries in by_temp.values():
        by_column: dict[str, dict[str, str]] = defaultdict(dict)
        for permanent, column in entries:
            by_column[column.casefold()][canonical_key(permanent)] = permanent

        for column_fold, permanents in by_column.items():
            perm_list = list(permanents.values())
            display_col = column_fold
            for _perm, col in entries:
                if col.casefold() == column_fold:
                    display_col = col
                    break
            for i, left_perm in enumerate(perm_list):
                for right_perm in perm_list[i + 1 :]:
                    left_key = canonical_key(left_perm)
                    right_key = canonical_key(right_perm)
                    if seed_keys is not None and (
                        left_key not in seed_keys or right_key not in seed_keys
                    ):
                        continue
                    ordered = (left_key, right_key) if left_key <= right_key else (right_key, left_key)
                    edge_key = (ordered[0], ordered[1], column_fold)
                    if edge_key in existing:
                        continue
                    existing.add(edge_key)
                    bridges.append(
                        TableRelationship(
                            left_qualified=left_perm,
                            right_qualified=right_perm,
                            join_type="INNER",
                            condition_text=f"{display_col} = {display_col}",
                            source_qualified=None,
                            occurrence_index=1,
                            confidence="inferred",
                        )
                    )
    return bridges
