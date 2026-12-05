BEGIN TRANSACTION;
CREATE TABLE requests (
                    id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, employee_id TEXT NOT NULL,
                    employee_name TEXT NOT NULL, manager_id TEXT NOT NULL, office TEXT NOT NULL,
                    equipment TEXT NOT NULL, reason TEXT NOT NULL, created_at TEXT NOT NULL,
                    status TEXT NOT NULL CHECK (status IN ('pending_manager','pending_it','approved','rejected')),
                    manager_decision TEXT, manager_at TEXT, manager_note TEXT,
                    it_decision TEXT, it_at TEXT, it_note TEXT
                );
INSERT INTO "requests" VALUES('0d2f9aaa3b074bbe93870809beca23aa','B','B201','Maya Lim','BM01','Singapore','Second monitor','R01 - I need a second screen to compare support tickets with system logs.','2026-12-05T18:47:01+00:00','approved','approve','2026-12-05T18:47:01+00:00','','approve','2026-12-05T18:47:01+00:00','');
INSERT INTO "requests" VALUES('786686192928454c9ea9a37a55976e4a','B','B201','Maya Lim','BM01','Singapore','Keyboard','R02 - Some keys stick while I type updates into the support ticket system.','2026-12-05T18:47:01+00:00','rejected','reject','2026-12-05T18:47:01+00:00','The current keyboard can be repaired by the service desk.',NULL,NULL,NULL);
INSERT INTO "requests" VALUES('af85ccd61a4e45b387029fbeb70aa27a','B','B201','Maya Lim','BM01','Singapore','USB flash drive','R03 - I need removable storage for diagnostic exports during field support.','2026-12-05T18:47:01+00:00','rejected','approve','2026-12-05T18:47:01+00:00','','reject','2026-12-05T18:47:02+00:00','This office requires an encrypted USB drive from the approved catalogue.');
INSERT INTO "requests" VALUES('97901eb0ecff45bc9fcb5ad63d273c43','B','B201','Maya Lim','BM01','Singapore','Mouse','R04 - My current mouse loses its connection during remote support sessions.','2026-12-05T18:47:02+00:00','pending_it','approve','2026-12-05T18:47:02+00:00','',NULL,NULL,NULL);
INSERT INTO "requests" VALUES('96d1dc4070e544c799d367f75065f14e','B','B201','Maya Lim','BM01','Singapore','Second monitor','R05 - I need an additional screen at the shared workstation in the support room.','2026-12-05T18:47:02+00:00','pending_manager',NULL,NULL,NULL,NULL,NULL,NULL);
CREATE INDEX requests_usage ON requests(tenant_id, status);
COMMIT;
