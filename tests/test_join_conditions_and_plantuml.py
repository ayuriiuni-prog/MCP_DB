from __future__ import annotations

from mcp_db.analyzer.join_conditions import (
    edge_label_for_relationship,
    edge_label_from_condition,
    is_spurious_self_relationship,
    parse_equality_columns,
    resolve_column_name,
)
from mcp_db.output.mermaid import generate_mermaid
from mcp_db.output.plantuml import generate_plantuml
from mcp_db.store.models import ColumnDef, ForeignKey, TableRelationship


def test_parse_equality_columns_strips_table_names() -> None:
    left, right = parse_equality_columns(
        "Заказы.[Каталог-прайс] = [Каталоги-Прайсы].Подстановка"
    )
    assert left == ["Каталог-прайс"]
    assert right == ["Подстановка"]


def test_edge_label_columns_only() -> None:
    label = edge_label_from_condition("z.NГлавный = od.NГлавный")
    assert label == "NГлавный = NГлавный"
    assert "z." not in label


def test_edge_label_uses_catalog_column_names() -> None:
    rel = TableRelationship(
        left_qualified="GBD_SQL.dbo.Заказы",
        right_qualified="GBD_SQL.dbo.Каталоги-Прайсы",
        join_type="INNER",
        condition_text="заказы.[каталог-прайс] = [Каталоги-Прайсы].подстановка",
        source_qualified="test",
        occurrence_index=1,
    )
    columns = {
        "GBD_SQL.dbo.Заказы": [
            ColumnDef("Каталог-прайс", "int", True, False, 1),
        ],
        "GBD_SQL.dbo.Каталоги-Прайсы": [
            ColumnDef("Подстановка", "int", False, True, 1),
        ],
    }
    label = edge_label_for_relationship(rel, columns)
    assert label == "Каталог-прайс = Подстановка"


def test_resolve_column_name_case_insensitive() -> None:
    cols = [ColumnDef("ClientID", "int", False, True, 1)]
    assert resolve_column_name("clientid", cols) == "ClientID"


def test_spurious_self_relationship_code_equals_code() -> None:
    rel = TableRelationship(
        left_qualified="GBD_SQL.dbo.Заказы",
        right_qualified="GBD_SQL.dbo.Заказы",
        join_type="INNER",
        condition_text="code = code",
        source_qualified="test",
        occurrence_index=1,
    )
    assert is_spurious_self_relationship(rel)


def test_plantuml_filters_self_code_edge() -> None:
    rels = [
        TableRelationship(
            left_qualified="GBD_SQL.dbo.Заказы",
            right_qualified="GBD_SQL.dbo.Заказы",
            join_type="INNER",
            condition_text="code = code",
            source_qualified="test",
            occurrence_index=1,
        ),
        TableRelationship(
            left_qualified="GBD_SQL.dbo.Заказы",
            right_qualified="GBD_SQL.dbo.Клиенты",
            join_type="INNER",
            condition_text="Заказы.Клиент = Клиенты.NКлиента",
            source_qualified="test",
            occurrence_index=2,
        ),
    ]
    puml = generate_plantuml(["GBD_SQL.dbo.Заказы"], rels)
    assert "code = code" not in puml
    assert "Клиент = NКлиента" in puml


def test_plantuml_entity_shows_pk_and_join_keys() -> None:
    rels = [
        TableRelationship(
            left_qualified="GBD_SQL.dbo.Заказы",
            right_qualified="GBD_SQL.dbo.Каталоги-Прайсы",
            join_type="INNER",
            condition_text="Заказы.[Каталог-прайс] = [Каталоги-Прайсы].Подстановка",
            source_qualified="test",
            occurrence_index=1,
        )
    ]
    columns = {
        "GBD_SQL.dbo.Заказы": [
            ColumnDef("NГлавный", "int", False, True, 1),
            ColumnDef("Каталог-прайс", "int", True, False, 2),
            ColumnDef("Клиент", "int", True, False, 3),
        ],
        "GBD_SQL.dbo.Каталоги-Прайсы": [
            ColumnDef("Подстановка", "int", False, True, 1),
            ColumnDef("Поставщик", "int", True, False, 2),
        ],
    }
    puml = generate_plantuml(
        ["GBD_SQL.dbo.Заказы"],
        rels,
        columns_by_table=columns,
        foreign_keys_by_table={
            "GBD_SQL.dbo.Заказы": [
                ForeignKey(
                    constraint_name="fk_catalog_pricelist",
                    column_name="Каталог-прайс",
                    ref_qualified="GBD_SQL.dbo.Каталоги-Прайсы",
                    ref_column_name="Подстановка",
                )
            ]
        },
    )
    assert "* NГлавный" in puml
    assert "<<PK>>" in puml
    assert "Каталог-прайс" in puml
    assert "<<FK>>" in puml
    assert "Каталоги-Прайсы.Подстановка" not in puml
    assert "Клиент" not in puml
    assert "Каталог-прайс = Подстановка" in puml
    assert "Заказы." not in puml


def test_edge_label_strips_table_names_fallback() -> None:
    label = edge_label_from_condition(
        "[Заказы].[Каталог-прайс] = [Каталоги-Прайсы].Подстановка"
    )
    assert label == "Каталог-прайс = Подстановка"
    assert "Заказы" not in label
    assert "Каталоги" not in label


def test_edge_label_strips_qualifiers_in_complex_condition() -> None:
    label = edge_label_from_condition(
        "ROEL_EURRUB.ratesofexchangeupdateid = заказы.ratesofexchange_update_id "
        "AND ROEL_EURRUB.currency_id = 1"
    )
    assert label == "ratesofexchangeupdateid = ratesofexchange_update_id"
    assert "currency_id" not in label
    assert "заказы." not in label
    assert "ROEL_EURRUB." not in label


def test_rejects_numeric_literals_as_columns() -> None:
    left, right = parse_equality_columns("currency_id = 1 AND currency2_id = 2")
    assert left == []
    assert right == []


def test_rejects_procedure_fragments_as_join_condition() -> None:
    from mcp_db.analyzer.join_conditions import is_valid_join_condition

    assert not is_valid_join_condition(
        "NГлавный = #tmp_nglavn') IS NOT NULL DROP TABLE #tmp_nglavn"
    )
    assert not is_valid_join_condition("OPEN curarchive\nFETCH NEXT FROM curarchive")
    assert edge_label_from_condition("currency_id = 1") == ""


def test_rejects_parameters_as_columns() -> None:
    left, right = parse_equality_columns("supplier_id = @p_Supplier")
    assert left == []
    assert right == []


def test_join_extraction_skips_numeric_where_predicate() -> None:
    from mcp_db.analyzer.tsql_joins import extract_joins_regex

    sql = (
        "FROM Заказы z INNER JOIN orderdrop od ON z.NГлавный = od.NГлавный "
        "WHERE z.Клиент = 1"
    )
    joins = extract_joins_regex(sql, "GBD_SQL", "dbo")
    assert any(
        left.endswith(".Заказы") and right.endswith(".orderdrop")
        for left, right, _j, _c in joins
    )
    assert all(" = 1" not in (cond or "") for _l, _r, _t, cond in joins)


def test_plantuml_edges_without_procedure_sources() -> None:
    rels = [
        TableRelationship(
            left_qualified="GBD_SQL.dbo.Заказы",
            right_qualified="GBD_SQL.dbo.Клиенты",
            join_type="INNER",
            condition_text="Заказы.Клиент = Клиенты.NКлиента",
            source_qualified="GBD_SQL.dbo.proc1",
            occurrence_index=1,
        ),
        TableRelationship(
            left_qualified="GBD_SQL.dbo.Заказы",
            right_qualified="GBD_SQL.dbo.Клиенты",
            join_type="INNER",
            condition_text="Заказы.Клиент = Клиенты.NКлиента",
            source_qualified="GBD_SQL.dbo.proc2",
            occurrence_index=2,
        ),
    ]
    puml = generate_plantuml(["GBD_SQL.dbo.Заказы"], rels)
    assert "Клиент = NКлиента" in puml
    assert "proc1" not in puml
    assert "GBD_SQL.dbo" not in puml.split("@enduml")[0].split(":")[-1]


def test_plantuml_single_field_entity_multiline() -> None:
    rels = [
        TableRelationship(
            left_qualified="GBD_SQL.dbo.Заказы",
            right_qualified="GBD_SQL.dbo.Клиенты",
            join_type="INNER",
            condition_text="Заказы.Клиент = Клиенты.NКлиента",
            source_qualified="test",
            occurrence_index=1,
        )
    ]
    puml = generate_plantuml(["GBD_SQL.dbo.Заказы"], rels)
    assert 'entity "Клиенты" as' in puml
    assert "NКлиента" in puml
    assert "<<FK" not in puml.split('entity "Клиенты"')[1].split("}")[0]
    assert '{ NКлиента }' not in puml.replace("\r\n", "\n")


def test_plantuml_cross_database_full_label() -> None:
    rels = [
        TableRelationship(
            left_qualified="GBD_SQL.dbo.Заказы",
            right_qualified="main.dbo.clients",
            join_type="INNER",
            condition_text="Заказы.Клиент = clients.№GBD",
            source_qualified="test",
            occurrence_index=1,
        )
    ]
    puml = generate_plantuml(["GBD_SQL.dbo.Заказы"], rels)
    assert 'entity "main.dbo.clients"' in puml
    assert 'entity "Заказы"' in puml


def test_plantuml_filters_invalid_join_keys() -> None:
    rels = [
        TableRelationship(
            left_qualified="GBD_SQL.dbo.Заказы",
            right_qualified="GBD_SQL.dbo.Currencies",
            join_type="INNER",
            condition_text="Заказы.currency_id = 1",
            source_qualified="test",
            occurrence_index=1,
        ),
        TableRelationship(
            left_qualified="GBD_SQL.dbo.Заказы",
            right_qualified="GBD_SQL.dbo.Клиенты",
            join_type="INNER",
            condition_text="Заказы.Клиент = Клиенты.NКлиента",
            source_qualified="test",
            occurrence_index=2,
        ),
    ]
    puml = generate_plantuml(["GBD_SQL.dbo.Заказы"], rels)
    assert "\n  1\n" not in puml.replace("\r\n", "\n")
    assert "Клиент = NКлиента" in puml


def test_plantuml_multi_database_seeds_all_full_labels() -> None:
    rels = [
        TableRelationship(
            left_qualified="GBD_SQL.dbo.Заказы",
            right_qualified="main.dbo.clients",
            join_type="INNER",
            condition_text="1=1",
            source_qualified="test",
            occurrence_index=1,
        )
    ]
    puml = generate_plantuml(["GBD_SQL.dbo.Заказы", "main.dbo.clients"], rels)
    assert 'entity "GBD_SQL.dbo.Заказы"' in puml
    assert 'entity "main.dbo.clients"' in puml


def test_plantuml_all_columns() -> None:
    rels = [
        TableRelationship(
            left_qualified="GBD_SQL.dbo.Заказы",
            right_qualified="GBD_SQL.dbo.Клиенты",
            join_type="INNER",
            condition_text="Заказы.Клиент = Клиенты.NКлиента",
            source_qualified="test",
            occurrence_index=1,
        )
    ]
    columns = {
        "GBD_SQL.dbo.Заказы": [
            ColumnDef("NГлавный", "int", False, True, 1),
            ColumnDef("Клиент", "int", True, False, 2),
        ],
        "GBD_SQL.dbo.Клиенты": [
            ColumnDef("NКлиента", "int", False, True, 1),
        ],
    }
    puml = generate_plantuml(
        ["GBD_SQL.dbo.Заказы"],
        rels,
        columns_by_table=columns,
        all_columns=True,
    )
    assert "NГлавный" in puml
    assert "Клиент" in puml
    assert "NКлиента" in puml


def test_plantuml_dedupes_case_insensitive_entities_and_columns() -> None:
    rels = [
        TableRelationship(
            left_qualified="GBD_SQL.dbo.ДеталиВДокументах",
            right_qualified="GBD_SQL.dbo.Документы",
            join_type="INNER",
            condition_text="ДеталиВДокументах.Документ = Документы.NДокумента",
            source_qualified="test",
            occurrence_index=1,
        ),
        TableRelationship(
            left_qualified="GBD_SQL.dbo.деталивдокументах",
            right_qualified="GBD_SQL.dbo.документы",
            join_type="INNER",
            condition_text="деталивдокументах.документ = документы.NДокумента",
            source_qualified="test",
            occurrence_index=2,
        ),
    ]
    columns = {
        "GBD_SQL.dbo.ДеталиВДокументах": [
            ColumnDef("NГлавный", "int", False, True, 1),
            ColumnDef("документ", "int", True, False, 2),
        ],
        "GBD_SQL.dbo.Документы": [
            ColumnDef("NДокумента", "int", False, True, 1),
        ],
    }
    puml = generate_plantuml(
        ["GBD_SQL.dbo.ДеталиВДокументах"],
        rels,
        columns_by_table=columns,
    )
    assert puml.count('entity "ДеталиВДокументах"') == 1
    assert puml.count('entity "Документы"') == 1
    assert "документ\n" not in puml or "Документ\n" not in puml.replace("документ", "", 1)
    assert puml.count("  документ") + puml.count("  Документ") <= 1


def test_plantuml_merges_code_column_case_variants_without_catalog() -> None:
    rels = [
        TableRelationship(
            left_qualified="GBD_SQL.dbo.Items",
            right_qualified="GBD_SQL.dbo.Other",
            join_type="INNER",
            condition_text="Items.Code = Other.code",
            source_qualified="test",
            occurrence_index=1,
        ),
        TableRelationship(
            left_qualified="GBD_SQL.dbo.Items",
            right_qualified="GBD_SQL.dbo.Third",
            join_type="INNER",
            condition_text="Items.code = Third.Code",
            source_qualified="test",
            occurrence_index=2,
        ),
    ]
    puml = generate_plantuml(["GBD_SQL.dbo.Items"], rels)
    items_block = puml.split('entity "Items"')[1].split("}")[0]
    assert sum(1 for line in items_block.splitlines() if "code" in line.casefold()) == 1


def test_mermaid_marks_pk_and_fk() -> None:
    rels = [
        TableRelationship(
            left_qualified="GBD_SQL.dbo.Заказы",
            right_qualified="GBD_SQL.dbo.Клиенты",
            join_type="INNER",
            condition_text="Заказы.Клиент = Клиенты.NКлиента",
            source_qualified="test",
            occurrence_index=1,
        )
    ]
    columns = {
        "GBD_SQL.dbo.Заказы": [
            ColumnDef("NГлавный", "int", False, True, 1),
            ColumnDef("Клиент", "int", True, False, 2),
        ],
        "GBD_SQL.dbo.Клиенты": [
            ColumnDef("NКлиента", "int", False, True, 1),
        ],
    }
    diagram = generate_mermaid(
        ["GBD_SQL.dbo.Заказы"],
        rels,
        columns_by_table=columns,
        foreign_keys_by_table={
            "GBD_SQL.dbo.Заказы": [
                ForeignKey(
                    constraint_name="fk_client",
                    column_name="Клиент",
                    ref_qualified="GBD_SQL.dbo.Клиенты",
                    ref_column_name="NКлиента",
                )
            ]
        },
    )
    assert "NГлавный PK" in diagram
    assert "Клиент" in diagram and "FK" in diagram
    assert "->" not in diagram
    assert "NКлиента PK" in diagram


def test_catalog_fk_not_inferred_from_joins() -> None:
    rels = [
        TableRelationship(
            left_qualified="GBD_SQL.dbo.Заказы",
            right_qualified="GBD_SQL.dbo.Клиенты",
            join_type="INNER",
            condition_text="Заказы.Клиент = Клиенты.NКлиента",
            source_qualified="test",
            occurrence_index=1,
        )
    ]
    columns = {
        "GBD_SQL.dbo.Заказы": [
            ColumnDef("NГлавный", "int", False, True, 1),
            ColumnDef("Клиент", "int", True, False, 2),
        ],
        "GBD_SQL.dbo.Клиенты": [
            ColumnDef("NКлиента", "int", False, True, 1),
        ],
    }
    puml = generate_plantuml(["GBD_SQL.dbo.Заказы"], rels, columns_by_table=columns)
    assert "<<FK" not in puml


def test_catalog_fk_skips_pk_column() -> None:
    columns = {
        "GBD_SQL.dbo.Parent": [ColumnDef("id", "int", False, True, 1)],
        "GBD_SQL.dbo.Child": [ColumnDef("id", "int", False, True, 1)],
    }
    puml = generate_plantuml(
        ["GBD_SQL.dbo.Child"],
        [],
        columns_by_table=columns,
        foreign_keys_by_table={
            "GBD_SQL.dbo.Child": [
                ForeignKey(
                    constraint_name="fk_child_parent",
                    column_name="id",
                    ref_qualified="GBD_SQL.dbo.Parent",
                    ref_column_name="id",
                )
            ]
        },
    )
    child_block = puml.split('entity "Child"')[1].split("}")[0]
    assert "<<FK" not in child_block
    assert "* id : int <<PK>>" in child_block
