"""Run with PHASE2_TEST_URL set to a disposable loopback database."""
import os
import unittest
from unittest.mock import patch
from urllib.parse import urlparse
from uuid import uuid4

import psycopg
from langchain_core.messages import AIMessage
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.graph import StateGraph, START, END
from psycopg.rows import dict_row

import run_agent
from src.graph.state import TravelState

URL = os.environ.get("PHASE2_TEST_URL")


@unittest.skipUnless(URL, "requires temporary local PostgreSQL")
class Checkpoints(unittest.TestCase):
    def test_both_modes_and_stale_resumes(self):
        self.assertIn(urlparse(URL).hostname, ("localhost", "127.0.0.1"))
        schema = "test_" + uuid4().hex
        with psycopg.connect(URL, autocommit=True, row_factory=dict_row) as conn:
            conn.execute(f"CREATE SCHEMA {schema}")
            try:
                conn.execute(f"SET search_path TO {schema}")
                saver = PostgresSaver(conn)
                saver.setup()
                builder = StateGraph(TravelState)
                builder.add_node("final_agent", lambda state: {
                    "messages": [AIMessage(content=state.get("destination", "Paris"))],
                    "destination": "Paris",
                })
                builder.add_edge(START, "final_agent")
                builder.add_edge("final_agent", END)
                graph = builder.compile(checkpointer=saver)
                with patch.object(run_agent, "get_travel_graph", return_value=graph), patch.object(run_agent, "emit") as emit:
                    turn = run_agent.run_turn
                    with self.assertRaises(run_agent.InvalidThread):
                        turn("resume", "missing", resume=True, expected="old", streaming=False)
                    turn("Paris", "one", resume=False, expected=None, streaming=False)
                    emit.assert_called_once()
                    first = emit.call_args.args[0]["checkpoint_id"]
                    turn("hotels", "one", resume=True, expected=first, streaming=True)
                    second = emit.call_args.args[0]
                    self.assertEqual(second["answer"], "Paris")
                    self.assertNotEqual(first, second["checkpoint_id"])
                    with self.assertRaises(run_agent.InvalidThread):
                        turn("stale", "one", resume=True, expected=first, streaming=False)
                    turn("again", "one", resume=True, expected=second["checkpoint_id"], streaming=False)
            finally:
                conn.execute(f"DROP SCHEMA {schema} CASCADE")
