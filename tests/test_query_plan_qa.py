"""Ensure the query-plan tool does not execute data-changing statements."""
import contextlib
import io
import unittest
from unittest.mock import Mock
from query_plan_qa import explain


class QueryPlanTests(unittest.TestCase):
    def test_fixed_explain_queries_use_bound_filters(self):
        cursor = Mock()
        cursor.description = [("table",), ("type",), ("key",), ("rows",), ("Extra",)]
        cursor.fetchall.return_value = [("job", "ALL", None, 2, "Using where")]
        with contextlib.redirect_stdout(io.StringIO()):
            explain(cursor)
        self.assertEqual(cursor.execute.call_count, 3)
        for call in cursor.execute.call_args_list:
            sql, params = call.args
            self.assertTrue(sql.startswith("EXPLAIN SELECT"))
            self.assertIn("NOT EXISTS", sql)
            self.assertIn("status='Open'", sql)
            self.assertEqual(sql.count("%s"), len(params))
        self.assertEqual(cursor.execute.call_args_list[1].args[1], ("%Irbid%", "remote"))
