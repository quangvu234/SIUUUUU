"""Cảnh báo AI dùng lịch sử đã lưu, không suy luận hay ghi nhãn khi xem thống kê."""
import csv
import json
import threading
import unittest
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

from fb_scraper.analysis.ai import client
from fb_scraper.browser.launcher import find_chrome
from fb_scraper.storage import ai_reviews, database as storage
from fb_scraper.web.dashboard.service import dashboard
from fb_scraper.web.server import AppServer
from tests.persistence_fixtures import PersistenceFixture
from tests.test_web import FakeJobs


def assessment(db, post_id, label="needs_verification", evidence=True):
    result = {"intent": "news", "topics": ["society"], "claims": [], "suggested_label": label,
              "reason": "Có yêu cầu nạp tiền trước khi làm việc.",
              "evidence": [{"source_id": "post", "quote": "Nạp tiền để nhận hoa hồng."}] if evidence else [],
              "missing_information": ["Cần kiểm tra đơn vị tuyển dụng."]}
    with db:
        db.execute("""INSERT INTO groq_assessments(post_id,data_version,created_at,requested_model,model,
            prompt_version,prompt_hash,input_hash,cache_key,config_snapshot,input_snapshot,result,usage)
            SELECT id,data_version,'2026-12-09','auto:scam-deep','test-model','test','hash','input','cache',
            '{}','{}',?,'{}' FROM posts WHERE id=?""", (json.dumps(result), post_id))


def editorial_assessment(db, post_id, decision='ALERT', priority='P2'):
    assessment(db,post_id)
    identity=db.execute('SELECT max(id) FROM groq_assessments').fetchone()[0]
    value=json.loads(db.execute('SELECT result FROM groq_assessments WHERE id=?',(identity,)).fetchone()[0])
    value.update(analysis_version='editorial-alert-v1',summary=value['reason'],targets=[],findings=[],limitations=[],reviewer_questions=[])
    value['alert']={'decision':decision,'priority':priority,'certainty':'medium','reason':value['reason'],'negative_content_origin':[]}
    with db:
        db.execute("UPDATE groq_assessments SET prompt_version='editorial-alert-v1',result=? WHERE id=?",(json.dumps(value),identity))
    return identity


class DashboardAITests(PersistenceFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.db = storage.init_db()
        self.addCleanup(self.db.close)
        self.ids = [storage.save_post(self.db, {"post_id": "ai-" + str(n), "text": "Nạp tiền để nhận hoa hồng."})
                    for n in range(4)]
        self.provider = self.enterContext(patch.object(client, "analyze", side_effect=AssertionError("No AI calls")))

    def report(self, **params):
        return dashboard({"period": ["all"], **params})

    def test_ai_counts_and_warnings_are_read_only_and_latest_only(self):
        assessment(self.db, self.ids[0])
        assessment(self.db, self.ids[0])
        assessment(self.db, self.ids[1], "no_claims", False)
        assessment(self.db, self.ids[2], "insufficient_data")
        before = self.db.total_changes
        report = self.report()
        m = report["metrics"]
        self.assertEqual([m[k] for k in ("posts", "analyzed", "ai_analyzed", "ai_scam", "ai_legit",
                                        "ai_uncertain", "ai_missing_evidence", "unassessed", "flagged")],
                         [4, 3, 3, 1, 1, 1, 1, 1, 1])
        alert, = report["alerts"]
        self.assertEqual(alert["warning_methods"], ["ai"])
        self.assertEqual(alert["ai_quote"], "Nạp tiền để nhận hoa hồng.")
        self.assertEqual(alert["ai_evidence_count"], 1)
        self.assertEqual(self.db.total_changes, before)
        self.assertRetiredStorageAbsent(self.db)
        self.provider.assert_not_called()
        assessment(self.db, self.ids[0], "no_claims")
        self.assertEqual(self.report()["metrics"]["flagged"], 0)
        self.assertEqual(self.report()["alerts"], [])

    def test_alert_table_is_editorial_only_current_latest_paginated_and_priority_sorted(self):
        editorial_assessment(self.db,self.ids[0])
        editorial_assessment(self.db,self.ids[0],'NO_ALERT','NONE')
        editorial_assessment(self.db,self.ids[1],'CONTEXT_REVIEW','P3')
        editorial_assessment(self.db,self.ids[2])
        storage.save_post(self.db,{'post_id':'ai-2','text':'Nội dung đã đổi sau phân tích.'})
        assessment(self.db,self.ids[3])
        for number in range(13):
            identity=storage.save_post(self.db,{'post_id':f'table-{number}','text':f'Bài mẫu {number}'})
            editorial_assessment(self.db,identity,priority='P1' if number==0 else 'P2')
        before=self.db.total_changes
        first=self.report()['alert_table'];second=self.report(alert_page=['2'])['alert_table']
        self.assertEqual((first['total'],len(first['items']),len(second['items'])),(13,10,3))
        self.assertEqual(first['items'][0]['editorial_priority'],'P1')
        items=first['items']+second['items']
        self.assertEqual(len({item['post_id'] for item in items}),13)
        self.assertTrue(all(item['editorial_decision']=='ALERT' and item['post_id'] not in self.ids for item in items))
        self.assertEqual(self.report(alert_page=['999'])['alert_table']['page'],2)
        for page in ('0','-1','abc','1000001'):
            with self.assertRaises(ValueError):self.report(alert_page=[page])
        self.assertEqual(self.db.total_changes,before)
        self.provider.assert_not_called()


    def test_content_change_excludes_stale_ai_until_new_assessment(self):
        identity = self.ids[0]
        assessment(self.db, identity)
        storage.save_post(self.db, {"post_id": "ai-0", "text": "Bài đã cập nhật."})
        m = self.report()["metrics"]
        self.assertEqual((m["ai_stale"], m["ai_analyzed"], m["flagged"], m["unassessed"]), (1, 0, 0, 4))
        self.assertEqual(self.report()["alerts"], [])
        assessment(self.db, identity)
        self.assertEqual(self.report()["metrics"]["ai_stale"], 0)
        self.assertEqual(self.report()["metrics"]["flagged"], 1)

    def test_final_reviews_leave_pending_queue_and_latest_review_controls_reopening(self):
        identity=editorial_assessment(self.db,self.ids[0])
        def save(verdict,expected):
            return ai_reviews.save({'assessment_id':identity,'expected_review_id':expected,'verdict':verdict})['human_review']['id']
        self.assertEqual(self.report()['alert_table']['total'],1)
        review=save('needs_evidence',None)
        self.assertEqual(self.report()['metrics']['editorial_pending'],1)
        review=save('correct',review)
        report=self.report()
        self.assertEqual((report['alert_table']['total'],report['alert_table']['items']),(0,[]))
        self.assertEqual((report['metrics']['editorial_pending'],report['metrics']['editorial_alert']),(0,1))
        review=save('incorrect',review)
        self.assertEqual(self.report()['alert_table']['total'],0)
        save('pending',review)
        self.assertEqual(self.report()['alert_table']['total'],1)
        old=self.report()['alert_table']['items'][0]['human_review']['id']
        save('correct',old)
        editorial_assessment(self.db,self.ids[0])
        current=self.report()['alert_table']
        self.assertEqual(current['total'],1)
        self.assertIsNone(current['items'][0]['human_review'])
        self.provider.assert_not_called()

    def test_completing_last_row_on_last_page_clamps_page_and_count(self):
        for number in range(11):
            identity=storage.save_post(self.db,{'post_id':f'close-{number}','text':'Bài mẫu.'})
            editorial_assessment(self.db,identity)
        last=self.report(alert_page=['2'])['alert_table']['items'][0]
        ai_reviews.save({'assessment_id':last['assessment_id'],'expected_review_id':None,'verdict':'incorrect'})
        table=self.report(alert_page=['2'])['alert_table']
        self.assertEqual((table['total'],table['page'],len(table['items'])),(10,1,10))

    def test_all_three_groups_have_independent_previews_and_ignore_stale_or_superseded_results(self):
        saved = {}
        for label, count in (("needs_verification", 12), ("insufficient_data", 8), ("no_claims", 6)):
            saved[label] = []
            for number in range(count):
                identity = storage.save_post(self.db, {"post_id": f"{label}-{number}", "text": "Nội dung mẫu"})
                saved[label].append(identity)
                assessment(self.db, identity, label)
        assessment(self.db, saved["needs_verification"][0], "no_claims")
        storage.save_post(self.db, {"post_id": "insufficient_data-0", "text": "Nội dung đã thay đổi"})
        changes = self.db.total_changes
        groups = self.report()["assessment_groups"]
        self.assertEqual([group["level"] for group in groups], ["REVIEW", "UNKNOWN", "NO_CLAIMS"])
        self.assertEqual([group["total"] for group in groups], [11, 7, 7])
        self.assertEqual([len(group["items"]) for group in groups], [5, 5, 5])
        identities = [item["post_id"] for group in groups for item in group["items"]]
        self.assertEqual(len(identities), len(set(identities)))
        self.assertNotIn(saved["insufficient_data"][0], identities)
        for group in groups:
            self.assertTrue(all(item["ai_label"] == group["label"] for item in group["items"]))
        self.assertEqual(self.db.total_changes, changes)
        self.provider.assert_not_called()


    def test_ai_obeys_source_keyword_and_date_without_duplicate_hits(self):
        identity = self.ids[0]
        with self.db:
            self.db.execute("INSERT INTO sources(id,source_type,source_label) VALUES(10,'group','A'),(11,'group','B')")
            self.db.execute("UPDATE posts SET source_id=10,collected_at='2026-12-08T17:00:00Z' WHERE id=?", (identity,))
            run = self.db.execute("INSERT INTO crawl_runs(started_at,config,status) VALUES('2026-12-09','{}','completed')").lastrowid
            self.db.execute("""INSERT INTO post_hits(run_id,post_id,found_at,discovery_key,keyword_snapshot)
                            VALUES(?,?,'2026-12-09','kw:abc','ABC')""", (run, identity))
        assessment(self.db, identity)
        params = {"origin": ["kw:abc"], "period": ["custom"], "from": ["2026-12-09"], "to": ["2026-12-09"]}
        self.assertEqual(self.report(**params)["metrics"]["ai_scam"], 1)
        self.assertEqual(self.report(origin=["s:11"])["metrics"]["ai_scam"], 0)
        self.assertEqual(self.report(**{**params, "from": ["2026-12-08"], "to": ["2026-12-08"]})["alerts"], [])
        self.assertEqual(self.report(**params)["assessment_groups"][0]["total"], 1)
        self.assertTrue(all(group["total"] == 0 for group in self.report(origin=["s:11"])["assessment_groups"]))


class DashboardAIUITests(PersistenceFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            chrome = find_chrome()
        except RuntimeError as error:
            raise unittest.SkipTest(str(error))
        cls.playwright = sync_playwright().start()
        cls.addClassCleanup(cls.playwright.stop)
        cls.browser = cls.playwright.chromium.launch(executable_path=str(chrome), headless=True)
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        super().setUp()
        self.db = storage.init_db()
        self.addCleanup(self.db.close)
        self.identity = storage.save_post(self.db, {"post_id": "ai-ui", "text": "Nạp tiền để nhận hoa hồng."})
        assessment(self.db, self.identity)
        self.provider = self.enterContext(patch.object(client, "request", side_effect=AssertionError("No AI calls")))
        self.enterContext(patch.object(AppServer, "browser_ready", return_value=False))
        self.server = AppServer(("127.0.0.1", 0), FakeJobs())
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"
        self.page = self.browser.new_page(viewport={"width": 1440, "height": 1000})
        self.addCleanup(self.page.close)
        self.errors = []
        self.page.on("pageerror", lambda error: self.errors.append(str(error)))

    def test_dashboard_opens_review_queue_and_exports_actual_counts_without_inference(self):
        editorial_assessment(self.db,self.identity)
        self.page.goto(self.base+'/dashboard?period=all')
        expect(self.page.locator('.dash-metric')).to_have_count(4)
        expect(self.page.locator('.metric-value').first).to_have_text('1')
        expect(self.page.locator('#data-progress')).to_contain_text('Đã thu thập')
        with self.page.expect_download() as event:self.page.locator('#export-report').click()
        with event.value.path().open(encoding='utf-8-sig',newline='') as handle:rows=list(csv.reader(handle))
        for row in [['Cảnh báo','1'],['Tổng số bài viết','1'],['Chưa phân tích','0']]:self.assertIn(row,rows)
        self.page.locator('#dashboard-alert-list a').first.click()
        self.page.get_by_role('tab',name='Phân tích & bằng chứng',exact=True).click()
        expect(self.page.locator('#queue-decision')).to_contain_text('Có yêu cầu nạp tiền trước khi làm việc.')
        self.provider.assert_not_called();self.assertEqual(self.errors,[])

    def test_old_empty_evidence_and_html_are_displayed_honestly_as_text(self):
        assessment(self.db,self.identity,'insufficient_data',False)
        with self.db:self.db.execute("UPDATE groq_assessments SET result=json_set(result,'$.reason',?) WHERE id=(SELECT max(id) FROM groq_assessments)",('<img src=x onerror=alert(1)>',))
        self.page.goto(self.base+'/posts?post=ai-ui&tab=ai')
        expect(self.page.locator('#queue-decision')).to_contain_text('AI chưa cung cấp trích dẫn')
        expect(self.page.locator('#queue-decision')).to_contain_text('<img src=x onerror=alert(1)>')
        expect(self.page.locator('#queue-decision img')).to_have_count(0)
        self.provider.assert_not_called();self.assertEqual(self.errors,[])

    def test_mobile_dashboard_links_to_only_pending_alerts(self):
        editorial_assessment(self.db,self.identity)
        for decision,priority in [('CONTEXT_REVIEW','P3'),('NO_ALERT','NONE')]:
            identity=storage.save_post(self.db,{'post_id':decision,'text':'Bài không thuộc hàng chờ cảnh báo.'})
            editorial_assessment(self.db,identity,decision,priority)
        self.page.set_viewport_size({'width':390,'height':844})
        self.page.goto(self.base+'/dashboard')
        expect(self.page.locator('#dashboard-alert-list')).not_to_contain_text('Bài không thuộc hàng chờ cảnh báo.')
        self.assertLessEqual(self.page.evaluate('document.documentElement.scrollWidth'),390)
        self.page.locator('#dashboard-alert-list a').first.click()
        expect(self.page.locator('.queue-item')).to_have_count(0)
        self.page.get_by_role('tab',name='Phân tích & bằng chứng',exact=True).click()
        expect(self.page.locator('#queue-decision')).to_contain_text('Có yêu cầu nạp tiền trước khi làm việc.')
        self.provider.assert_not_called();self.assertEqual(self.errors,[])

    def test_review_conflicts_final_completion_and_explicit_reopening(self):
        identity=editorial_assessment(self.db,self.identity)
        before=self.db.execute('SELECT * FROM groq_assessments').fetchall()
        self.page.goto(self.base+'/posts?level=ALERT&review=unreviewed')
        self.page.locator('.queue-item').click()
        self.page.get_by_role('tab',name='Đánh giá',exact=True).click()
        other=self.browser.new_page();self.addCleanup(other.close);other.goto(self.page.url)
        expect(other.locator('#detail-review .alert-review')).to_be_visible()
        self.page.get_by_role('button',name='Cần thêm bằng chứng',exact=True).click()
        expect(self.page.locator('#detail-review .alert-review')).to_have_attribute('data-verdict','needs_evidence')
        other.get_by_role('button',name='Chính xác',exact=True).click()
        expect(other.locator('#detail-review [role=alert]')).to_contain_text('màn hình khác')
        other.reload();expect(other.get_by_role('button',name='Cần thêm bằng chứng',exact=True)).to_have_attribute('aria-pressed','true')
        other.get_by_role('button',name='Chính xác',exact=True).click()
        expect(other.locator('#detail-review .alert-review')).to_have_attribute('data-verdict','correct')
        expect(other.locator('#detail-review .alert-review-actions')).to_be_hidden()
        other.locator('#detail-back').click()
        expect(other.locator('.queue-item')).to_have_count(0)
        self.page.goto(self.base+'/dashboard');expect(self.page.locator('.metric-value').first).to_have_text('0')
        self.page.goto(self.base+'/posts?post=ai-ui&tab=ai')
        self.page.get_by_role('tab',name='Đánh giá',exact=True).click()
        detail=self.page.get_by_role('region',name='Đánh giá ALERT',exact=True)
        expect(detail).to_have_attribute('data-verdict','correct')
        expect(detail.locator('.alert-review-actions')).to_be_hidden()
        detail.get_by_role('button',name='Sửa đánh giá',exact=True).click()
        expect(detail.get_by_role('button',name='Chính xác',exact=True)).to_be_disabled()
        detail.get_by_role('button',name='Cần thêm bằng chứng',exact=True).click()
        expect(detail).to_have_attribute('data-verdict','needs_evidence')
        self.page.goto(self.base+'/posts?level=ALERT&review=unreviewed');expect(self.page.locator('.queue-item')).to_have_count(1)
        self.assertEqual(self.db.execute('SELECT * FROM groq_assessments').fetchall(),before)
        self.provider.assert_not_called();self.assertEqual(self.errors,[])

    def test_review_queue_pagination_preserves_date_source_and_priority(self):
        source_id=self.db.execute('SELECT source_id FROM posts WHERE id=?',(self.identity,)).fetchone()[0]
        for number in range(35):
            identity=storage.save_post(self.db,{'post_id':f'alert-{number}','text':f'Bài cảnh báo số {number}'})
            with self.db:self.db.execute("UPDATE posts SET collected_at='2026-12-09T01:00:00Z',source_id=? WHERE id=?",(source_id,identity))
            editorial_assessment(self.db,identity,priority='P1' if number==0 else 'P2')
        self.page.goto(self.base+f'/posts?level=ALERT&review=unreviewed&period=custom&from=2026-12-09&to=2026-12-09&origin=s:{source_id}')
        expect(self.page.locator('.queue-item')).to_have_count(10)
        expect(self.page.locator('#queue-page-count')).to_have_text('Trang 1 / 4')
        expect(self.page.locator('.content-row').first).to_contain_text('Đã phân tích')
        self.assertEqual(self.page.locator('#queue-status option').all_text_contents(),
                         ['Tất cả kiểm duyệt','Đã kiểm duyệt','Chưa kiểm duyệt'])
        self.page.get_by_role('button',name='Trang 2',exact=True).click()
        expect(self.page.locator('#queue-page-info')).to_have_text('11–20 / 35 bài viết')
        expect(self.page.get_by_role('button',name='Trang 2',exact=True)).to_have_attribute('aria-current','page')
        self.page.locator('#queue-page-size').select_option('30')
        expect(self.page.locator('.queue-item')).to_have_count(30)
        expect(self.page.locator('.content-row').first).to_contain_text('Đã phân tích')
        first=self.page.locator('.queue-item').evaluate_all('nodes=>nodes.map(n=>n.dataset.key)')
        self.page.locator('#queue-next').click();expect(self.page.locator('.queue-item')).to_have_count(5)
        expect(self.page.locator('#queue-page-info')).to_have_text('31–35 / 35 bài viết')
        second=self.page.locator('.queue-item').evaluate_all('nodes=>nodes.map(n=>n.dataset.key)')
        self.assertFalse(set(first)&set(second))
        self.page.locator('.queue-item').first.click()
        expect(self.page.locator('#queue-content')).to_contain_text('Bài cảnh báo số')
        self.assertIn('offset=30',self.page.url)
        self.assertIn('limit=30',self.page.url)
        self.page.reload();expect(self.page.locator('#queue-content')).to_contain_text('Bài cảnh báo số')
        self.page.locator('#detail-back').click()
        expect(self.page.locator('#queue-page-info')).to_have_text('31–35 / 35 bài viết')
        expect(self.page.locator('#queue-page-size')).to_have_value('30')
        self.assertEqual(self.page.locator('.queue-item').evaluate_all('nodes=>nodes.map(n=>n.dataset.key)'),second)
        self.page.locator('#queue-prev').click();expect(self.page.locator('.queue-item')).to_have_count(30)
        self.provider.assert_not_called();self.assertEqual(self.errors,[])
