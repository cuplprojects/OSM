import datetime
import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from database.sync_service import DatabaseSyncService


class _FakeCursor:
    def __init__(self, state: dict, is_peer: bool = False):
        self.state = state
        self.is_peer = is_peer
        self._results = []
        self.lastrowid = 0
        self.rowcount = 0

    def execute(self, sql: str, params=()):
        q = " ".join(sql.strip().split())
        q_low = q.lower()
        self._results = []
        self.rowcount = 0

        if q_low.startswith("show tables like"):
            tbl = params[0] if params else ""
            if "scripts" in q_low or tbl.lower() == "scripts":
                self._results = [{"Tables_in_db": "scripts"}] if self.is_peer else []
            return

        if q_low.startswith("show tables"):
            self._results = [{"t": "scripts"}] if self.is_peer else [{"t": "pdf_records"}]
            return

        if q_low.startswith("show index from"):
            tbl_key = "peer_indexes" if self.is_peer else "local_indexes"
            self._results = list(self.state.get(tbl_key, []))
            return

        if q_low.startswith("alter table") and "drop index" in q_low:
            key_name = q.split("DROP INDEX", 1)[1].strip().strip("`")
            if self.is_peer:
                self.state["dropped_peer_indexes"].append(key_name)
                self.state["peer_indexes"] = [
                    r for r in self.state["peer_indexes"] if r["Key_name"] != key_name
                ]
            return

        if self.is_peer:
            if q_low.startswith("select * from `scripts`"):
                self._results = [dict(r) for r in self.state["peer_scripts"]]
            elif q_low.startswith("select id from `scripts`"):
                bc, url = params
                self._results = [
                    {"Id": r["Id"]}
                    for r in self.state["peer_scripts"]
                    if r["GeneratedBarcode"] == bc and r["CleanPdfUrl"] == url
                ][:1]
            elif q_low.startswith("insert into `scripts`"):
                self.assert_not_upsert(q_low)
                # Enforce unique index if still present in peer_indexes
                gen_bc = params[1]
                has_unique = any(
                    r["Column_name"].lower() == "generatedbarcode" and int(r["Non_unique"]) == 0
                    for r in self.state["peer_indexes"]
                )
                if has_unique and any(r["GeneratedBarcode"] == gen_bc for r in self.state["peer_scripts"]):
                    err = RuntimeError(f"1062 (23000): Duplicate entry '{gen_bc}' for key 'IX_Scripts_GeneratedBarcode'")
                    err.errno = 1062
                    raise err
                next_id = max([r["Id"] for r in self.state["peer_scripts"]], default=0) + 1
                self.state["peer_scripts"].append({
                    "Id": next_id,
                    "InBuiltBarcode": params[0],
                    "GeneratedBarcode": gen_bc,
                    "ProjectPaperId": params[2],
                    "ProjectId": params[3],
                    "CleanPdfUrl": params[4],
                    "Status": params[5],
                    "CreatedAt": params[6],
                })
                self.lastrowid = next_id
                self.rowcount = 1
        else:
            if q_low.startswith("select * from pdf_records where id ="):
                rid = params[0]
                self._results = [dict(r) for r in self.state["local_pdf_records"] if r["id"] == rid][:1]
            elif q_low.startswith("select * from pdf_records"):
                self._results = [dict(r) for r in self.state["local_pdf_records"]]
            elif q_low.startswith("select id, sync_status, status from pdf_records where pdf_id ="):
                pid = params[0]
                self._results = [dict(r) for r in self.state["local_pdf_records"] if str(r.get("pdf_id")) == str(pid)][:1]
            elif "where generated_barcode = %s and pdf_location = %s" in q_low:
                bc, loc = params
                self._results = [
                    dict(r)
                    for r in self.state["local_pdf_records"]
                    if r["generated_barcode"] == bc and r["pdf_location"] == loc and not r.get("pdf_id")
                ][:1]
            elif "where inbuilt_barcode = %s and pdf_location = %s" in q_low:
                ibc, loc = params
                self._results = [
                    dict(r)
                    for r in self.state["local_pdf_records"]
                    if r.get("inbuilt_barcode") == ibc and r["pdf_location"] == loc and not r.get("pdf_id")
                ][:1]
            elif q_low.startswith("insert into pdf_records"):
                next_id = max([r["id"] for r in self.state["local_pdf_records"]], default=0) + 1
                self.state["local_pdf_records"].append({
                    "id": next_id,
                    "project_id": params[0],
                    "projectpaperid": params[1],
                    "pdf_name": params[2],
                    "pdf_location": params[3],
                    "generated_barcode": params[4],
                    "inbuilt_barcode": params[5],
                    "total_pages": params[6],
                    "status": params[7],
                    "created_at": params[8],
                    "pdf_id": params[9],
                    "sync_status": 1,
                })
                self.lastrowid = next_id
                self.rowcount = 1
            elif q_low.startswith("update pdf_records set sync_status = 1"):
                pdf_id_val, rid = params
                for r in self.state["local_pdf_records"]:
                    if r["id"] == rid:
                        r["sync_status"] = 1
                        if pdf_id_val is not None:
                            r["pdf_id"] = pdf_id_val
                        self.rowcount = 1
            elif q_low.startswith("show columns from pdf_records"):
                self._results = [{"Field": "col"}]

    @staticmethod
    def assert_not_upsert(q_low: str):
        if "on duplicate key update" in q_low:
            raise AssertionError("Sync push must INSERT new entry rather than ON DUPLICATE KEY UPDATE")

    def fetchall(self):
        return list(self._results)

    def fetchone(self):
        return self._results[0] if self._results else None


class _FakeConn:
    def __init__(self, state: dict, is_peer: bool = False):
        self.state = state
        self.is_peer = is_peer

    def cursor(self, dictionary: bool = False):
        return _FakeCursor(self.state, is_peer=self.is_peer)

    def commit(self):
        pass

    def close(self):
        pass


class TestSyncDuplicateBarcode(unittest.TestCase):
    def _make_svc(self):
        svc = object.__new__(DatabaseSyncService)
        return svc

    def test_sync_creates_new_peer_entry_on_same_barcode_without_updating_existing(self):
        svc = self._make_svc()
        now = datetime.datetime(2026, 12, 5, 15, 0, 0)
        state = {
            "local_indexes": [
                {"Key_name": "PRIMARY", "Column_name": "id", "Non_unique": 0},
                {"Key_name": "idx_pdf_generated_barcode", "Column_name": "generated_barcode", "Non_unique": 1},
            ],
            "peer_indexes": [
                {"Key_name": "PRIMARY", "Column_name": "Id", "Non_unique": 0},
                {"Key_name": "IX_Scripts_GeneratedBarcode", "Column_name": "GeneratedBarcode", "Non_unique": 0},
                {"Key_name": "idx_scripts_gen_bc", "Column_name": "GeneratedBarcode", "Non_unique": 1},
            ],
            "dropped_peer_indexes": [],
            "peer_scripts": [
                {
                    "Id": 500,
                    "InBuiltBarcode": "IN-1",
                    "GeneratedBarcode": "EXAM2026-001",
                    "ProjectPaperId": 1,
                    "ProjectId": 1,
                    "CleanPdfUrl": "OSM/1/1/copies/EXAM2026-001_first.pdf",
                    "Status": "pending",
                    "CreatedAt": now,
                }
            ],
            "local_pdf_records": [
                {
                    "id": 1,
                    "pdf_id": "500",
                    "project_id": 1,
                    "projectpaperid": 1,
                    "pdf_name": "EXAM2026-001_first.pdf",
                    "pdf_location": "OSM/1/1/copies/EXAM2026-001_first.pdf",
                    "generated_barcode": "EXAM2026-001",
                    "inbuilt_barcode": "IN-1",
                    "total_pages": 4,
                    "status": "pending",
                    "sync_status": 1,
                    "created_at": now,
                },
                {
                    "id": 2,
                    "pdf_id": None,
                    "project_id": 1,
                    "projectpaperid": 1,
                    "pdf_name": "EXAM2026-001_second.pdf",
                    "pdf_location": "OSM/1/1/copies/EXAM2026-001_second.pdf",
                    "generated_barcode": "EXAM2026-001",
                    "inbuilt_barcode": "IN-1",
                    "total_pages": 6,
                    "status": "pending",
                    "sync_status": 0,
                    "created_at": now,
                },
            ],
        }
        loc_cur = _FakeCursor(state, is_peer=False)
        peer_cur = _FakeCursor(state, is_peer=True)

        pulled, pushed = svc._sync_pdf_records(loc_cur, peer_cur)
        self.assertEqual(pushed, 1)
        self.assertEqual(pulled, 0)
        self.assertEqual(state["dropped_peer_indexes"], ["IX_Scripts_GeneratedBarcode"])
        self.assertEqual(len(state["peer_scripts"]), 2)
        self.assertEqual(state["peer_scripts"][0]["CleanPdfUrl"], "OSM/1/1/copies/EXAM2026-001_first.pdf")
        self.assertEqual(state["peer_scripts"][1]["Id"], 501)
        self.assertEqual(state["peer_scripts"][1]["GeneratedBarcode"], "EXAM2026-001")
        self.assertEqual(state["peer_scripts"][1]["CleanPdfUrl"], "OSM/1/1/copies/EXAM2026-001_second.pdf")
        self.assertEqual(state["local_pdf_records"][1]["sync_status"], 1)
        self.assertEqual(state["local_pdf_records"][1]["pdf_id"], "501")

        # Subsequent sync keeps both entries distinct on both sides and pulls/pushes zero duplicates
        pulled2, pushed2 = svc._sync_pdf_records(loc_cur, peer_cur)
        self.assertEqual((pulled2, pushed2), (0, 0))
        self.assertEqual(len(state["peer_scripts"]), 2)
        self.assertEqual(len(state["local_pdf_records"]), 2)

    def test_push_single_record_to_scripts_creates_new_entry_without_overwrite(self):
        svc = self._make_svc()
        now = datetime.datetime(2026, 12, 5, 15, 5, 0)
        state = {
            "local_indexes": [],
            "peer_indexes": [
                {"Key_name": "IX_Scripts_GeneratedBarcode", "Column_name": "GeneratedBarcode", "Non_unique": 0},
            ],
            "dropped_peer_indexes": [],
            "peer_scripts": [
                {
                    "Id": 10,
                    "InBuiltBarcode": "B1",
                    "GeneratedBarcode": "EXAM-DUP-1",
                    "ProjectPaperId": 1,
                    "ProjectId": 1,
                    "CleanPdfUrl": "first.pdf",
                    "Status": "pending",
                    "CreatedAt": now,
                }
            ],
            "local_pdf_records": [
                {
                    "id": 99,
                    "pdf_id": None,
                    "project_id": 1,
                    "projectpaperid": 1,
                    "pdf_name": "second.pdf",
                    "pdf_location": "second.pdf",
                    "generated_barcode": "EXAM-DUP-1",
                    "inbuilt_barcode": "B1",
                    "total_pages": 2,
                    "status": "pending",
                    "sync_status": 0,
                    "created_at": now,
                }
            ],
        }
        loc_conn = _FakeConn(state, is_peer=False)
        peer_conn = _FakeConn(state, is_peer=True)
        with patch.object(svc, "get_local_connection", return_value=loc_conn), \
             patch.object(svc, "get_peer_connection", return_value=peer_conn):
            ok = svc.push_single_record_to_scripts(99)

        self.assertTrue(ok)
        self.assertEqual(len(state["peer_scripts"]), 2)
        self.assertEqual(state["peer_scripts"][0]["CleanPdfUrl"], "first.pdf")
        self.assertEqual(state["peer_scripts"][1]["Id"], 11)
        self.assertEqual(state["peer_scripts"][1]["GeneratedBarcode"], "EXAM-DUP-1")
        self.assertEqual(state["peer_scripts"][1]["CleanPdfUrl"], "second.pdf")
        self.assertEqual(state["local_pdf_records"][0]["pdf_id"], "11")
        self.assertEqual(state["local_pdf_records"][0]["sync_status"], 1)


if __name__ == "__main__":
    unittest.main()
