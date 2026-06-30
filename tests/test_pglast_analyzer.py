from __future__ import annotations

from mcp_db.analyzer.parser import analyze_sql, analysis_to_relationships


def test_postgres_view_joins() -> None:
    sql = """
    SELECT u.id
    FROM public.users u
    JOIN public.orders o ON u.id = o.user_id
    """
    result = analyze_sql(
        sql,
        dialect="postgres",
        default_database="mydb",
        default_schema="public",
    )
    tables = {t[0] for t in result.table_usages}
    assert "mydb.public.users" in tables
    assert "mydb.public.orders" in tables
    assert len(result.joins) >= 1

    rels = analysis_to_relationships(
        result,
        source_qualified="mydb/public.v_users",
        default_database="mydb",
        default_schema="public",
    )
    pairs = {(r.left_qualified, r.right_qualified) for r in rels}
    assert ("mydb.public.users", "mydb.public.orders") in pairs or (
        "mydb.public.orders",
        "mydb.public.users",
    ) in pairs


def test_postgres_plpgsql_function() -> None:
    sql = """
    CREATE OR REPLACE FUNCTION public.calc()
    RETURNS void
    LANGUAGE plpgsql
    AS $func$
    BEGIN
      INSERT INTO public.logs (msg) VALUES ('x');
      UPDATE public.accounts SET bal = bal + 1 WHERE id = 1;
      PERFORM public.other_func(1);
    END;
    $func$;
    """
    result = analyze_sql(
        sql,
        dialect="postgres",
        default_database="mydb",
        default_schema="public",
    )
    tables = {t[0] for t in result.table_usages}
    actions = {(t[0], t[1]) for t in result.table_usages}
    assert "mydb.public.logs" in tables
    assert "mydb.public.accounts" in tables
    assert ("mydb.public.logs", "INSERT") in actions
    assert ("mydb.public.accounts", "UPDATE") in actions
    exec_targets = {t[0] for t in result.exec_calls}
    assert "mydb.public.other_func" in exec_targets


def test_postgres_plpgsql_function_joins() -> None:
    sql = """
    CREATE OR REPLACE FUNCTION warehouse.add_order_to_report()
    RETURNS void
    LANGUAGE plpgsql
    AS $func$
    BEGIN
      UPDATE warehouse.orders o
      SET reports_id = r.reports_id
      FROM warehouse.reports r
      JOIN warehouse.orders_list ol ON o.orders_id = ol.orders_id
      WHERE r.reports_id = ol.nglavn;
    END;
    $func$;
    """
    result = analyze_sql(
        sql,
        dialect="postgres",
        default_database="site",
        default_schema="warehouse",
    )
    tables = {t[0] for t in result.table_usages}
    assert "site.warehouse.orders" in tables
    assert "site.warehouse.reports" in tables
    assert "site.warehouse.orders_list" in tables
    assert len(result.joins) >= 1

    rels = analysis_to_relationships(
        result,
        source_qualified="pg_site/site.warehouse.add_order_to_report",
        default_database="site",
        default_schema="warehouse",
    )
    pairs = {(r.left_qualified, r.right_qualified) for r in rels}
    assert ("site.warehouse.reports", "site.warehouse.orders_list") in pairs or (
        "site.warehouse.orders_list",
        "site.warehouse.reports",
    ) in pairs


def test_postgres_update_from_subquery_joins() -> None:
    sql = """
    UPDATE warehouse.reports r
    SET reports_sum = a.s
    FROM (
        SELECT sum(rilsc.quantity) AS s, o.reports_id
        FROM warehouse.orders o
        INNER JOIN warehouse.orders_list ol ON ol.orders_id = o.orders_id
        INNER JOIN warehouse.sold_codes sc ON sc.nglavn = ol.nglavn
        WHERE o.reports_id = 1
        GROUP BY o.reports_id
    ) a
    WHERE a.reports_id = r.reports_id;
    """
    result = analyze_sql(
        sql,
        dialect="postgres",
        default_database="site",
        default_schema="warehouse",
    )
    tables = {t[0] for t in result.table_usages}
    assert "site.warehouse.orders" in tables
    assert "site.warehouse.orders_list" in tables
    assert "site.warehouse.sold_codes" in tables
    assert len(result.joins) >= 1


def test_postgres_joins_stable_after_many_analyses() -> None:
    join_sql = """
    SELECT a.id
    FROM public.t1 a
    JOIN public.t2 b ON a.id = b.a_id
        AND b.active = true
    """
    target_sql = """
    CREATE OR REPLACE FUNCTION warehouse.add_order_to_report()
    RETURNS void
    LANGUAGE plpgsql
    AS $func$
    BEGIN
      UPDATE warehouse.orders o
      SET reports_id = r.reports_id
      FROM warehouse.reports r
      JOIN warehouse.orders_list ol ON o.orders_id = ol.orders_id
      WHERE r.reports_id = ol.nglavn;
    END;
    $func$;
    """
    for _ in range(300):
        analyze_sql(
            join_sql,
            dialect="postgres",
            default_database="mydb",
            default_schema="public",
        )

    result = analyze_sql(
        target_sql,
        dialect="postgres",
        default_database="site",
        default_schema="warehouse",
    )
    assert len(result.joins) >= 1


def test_postgres_trigger_metadata() -> None:
    sql = """
    CREATE TRIGGER trg
    AFTER INSERT ON public.accounts
    FOR EACH ROW
    EXECUTE FUNCTION public.on_insert();
    """
    result = analyze_sql(
        sql,
        dialect="postgres",
        default_database="mydb",
        default_schema="public",
    )
    refs = {(t[0], t[1]) for t in result.table_usages}
    assert ("mydb.public.accounts", "REFERENCES") in refs
    assert any(t[0] == "mydb.public.on_insert" for t in result.exec_calls)
