"""A weekly release must switch all report media together and fail closed."""
from copy import deepcopy
import json
import re
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from backend import report_page


class WeeklyReportTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.weekly = self.root / 'weekly'
        self.version = '2026-11-16-123456abcdef'
        self.release = self.weekly / self.version
        self.release.mkdir(parents=True)
        self.manifest_path = self.root / 'current.json'
        self.context_path = self.root / 'context.json'
        self.url = f'/weekly/{self.version}'
        self.manifest = {
            'schemaVersion': 1, 'version': self.version, 'week': '2026-11-16',
            'createdAt': '2026-11-15T15:30:00Z', 'width': 540, 'height': 960, 'duration': 2.0,
            'analysisUrl': f'{self.url}/analysis.json',
            'videos': {mode: f'{self.url}/{mode}.mp4' for mode in report_page.VIDEO_MODES},
            'posters': {mode: f'{self.url}/{mode}.webp' for mode in report_page.VIDEO_MODES},
            'moments': [{'time': time, 'url': f'{self.url}/moment-{index}.webp'} for index, time in enumerate((0.25, 1.0, 1.75), 1)],
        }
        for group in ('videos', 'posters'):
            for url in self.manifest[group].values():
                (self.release / Path(url).name).write_bytes(b'prepared asset')
        for moment in self.manifest['moments']:
            (self.release / Path(moment['url']).name).write_bytes(b'prepared poster')
        self.analysis = {
            'duration': 2.0, 'sampleInterval': 0.5,
            'frames': [
                {'t': 0, 'motionPercent': 0, 'zones': [0] * 9, 'measured': False},
                {'t': 0.5, 'motionPercent': 4, 'zones': [1] * 9, 'measured': True},
                {'t': 1.0, 'motionPercent': 2, 'zones': [1] * 9, 'measured': True},
            ],
            'summary': {'averageMotionPercent': 3, 'peakMotionPercent': 4, 'peakTime': 0.5, 'activeZoneLabel': '중앙'},
        }
        self.write_analysis()
        self.write_manifest()
        self.patch = patch.multiple(report_page, WEEKLY_DIR=self.weekly, WEEKLY_MANIFEST_FILE=self.manifest_path, VIDEO_CONTEXT_FILE=self.context_path)
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def write_analysis(self):
        (self.release / 'analysis.json').write_text(json.dumps(self.analysis), encoding='utf-8')

    def write_manifest(self):
        self.manifest_path.write_text(json.dumps(self.manifest), encoding='utf-8')

    def archived(self, version, source, stamp):
        directory = self.weekly / version
        directory.mkdir()
        manifest = {
            "schemaVersion": 1, "version": version, "createdAt": stamp, "duration": 22.583,
            "sourceSha256": source * 64, "videos": {"farm": f"/weekly/{version}/farm.mp4"},
            "posters": {"farm": f"/weekly/{version}/farm.webp"},
        }
        for name in ("farm.mp4", "farm.webp"):
            (directory / name).write_bytes(b"media")
        (directory / "manifest.json").write_text(json.dumps(manifest))
        return directory

    @patch.dict("os.environ", {"RENDER_EXTERNAL_URL": "https://farm.example/"})
    def test_share_card_precedes_page_scripts_and_links_to_public_clips(self):
        version = "2026-11-09-aaaaaaaaaaaa"
        self.archived(version, "a", "2026-11-09T01:00:00Z")
        self.manifest["archive"] = [version]
        self.write_manifest()
        image = "/assets/farm-friends/farm-preview-v1.jpg"
        self.assertTrue((report_page.BASE_DIR / "static" / image.lstrip("/")).is_file())
        for video, suffix in (("", ""), (version, "?video=" + version), ("unpublished", "")):
            with self.subTest(video=video):
                head = report_page.render_report("EGG-0001", {}, video=video).split("<script", 1)[0]
                self.assertIn(f'property="og:url" content="https://farm.example/p/EGG-0001{suffix}"', head)
                self.assertEqual(head.count('property="og:image"'), 1)
                self.assertIn(f'property="og:image" content="https://farm.example{image}"', head)
                self.assertIn(f'name="twitter:image" content="https://farm.example{image}"', head)
                self.assertIn('property="og:description"', head)
                self.assertNotIn("farm-notice", head)

    def test_archive_is_opt_in_sorted_by_korean_date_and_keeps_same_day_clips(self):
        one = "2026-11-09-aaaaaaaaaaaa"
        two = "2026-11-09-bbbbbbbbbbbb"
        other = "2026-11-09-cccccccccccc"
        self.archived(one, "a", "2026-11-08T15:01:00Z")
        self.archived(two, "b", "2026-11-09T01:00:00Z")
        self.archived(other, "c", "2026-11-11T04:00:00Z")
        self.manifest["archive"] = [one, two, one, self.version]
        self.write_manifest()
        self.context_path.write_text(json.dumps({"archive_titles": {one: "마당 <왼쪽>"}}))
        page = report_page.render_report("EGG-0001", {})
        self.assertEqual(page.count('data-posted="2026-11-09"'), 2)
        self.assertNotIn('data-posted="2026-11-16"', page)
        self.assertLess(page.index(two), page.index(one))
        self.assertIn("마당 &lt;왼쪽&gt;", page)
        self.assertIn("0:23", page)
        self.assertNotIn(other, page)
        self.assertNotIn(one, report_page.render_report("EGG-OTHER", {}))
        self.assertIn(f'<source src="{self.url}/farm.mp4"', page)

    def test_outdoor_shelf_keeps_dates_and_old_links_only_for_published_clips(self):
        first, second, later, missing = [f"2026-11-09-{n:012x}" for n in range(4)]
        for day, version in enumerate([first, second, later, missing], 9):
            self.archived(version, "abcd"[day-9], f"2026-11-{day:02d}T09:00:00Z")
        self.manifest["archive"] = [later, second, first]
        self.write_manifest()
        self.context_path.write_text(json.dumps({
            "archive_first": [missing, first, second],
            "previous_versions": {"old": first, "invalid": missing},
            "by_source": {"b"*64: {"collection": "마당 <오른쪽>"}},
        }))
        page = report_page.render_report("EGG-0001", {})
        self.assertLess(page.index(first), page.index(second))
        self.assertLess(page.index(second), page.index(later))
        self.assertIn('2026년 11월 9일', page)
        self.assertIn('마당 &lt;오른쪽&gt;', page)
        self.assertNotIn('2026년 11월 10일', page)
        self.assertNotIn('구매일', page)
        self.assertNotIn('id="archive-more"', page)
        self.assertIn('id="archive-next"', page)
        self.assertNotIn(missing, page)
        self.assertEqual(report_page.render_report("EGG-0001", {}, video="invalid"), page)
        self.assertIn(f'<source src="/weekly/{first}/farm.mp4"', report_page.render_report("EGG-0001", {}, video="old"))

    def test_archive_skips_duplicate_sources_bad_paths_and_other_products(self):
        versions = [f"2026-11-09-{i:012x}" for i in range(10)]
        self.manifest.update(sourceSha256="f" * 64, archive=versions + ["../private", {}, None])
        self.write_manifest()
        for version, source in zip(versions, "aafbcdbeef"):
            self.archived(version, source, "2026-11-09T15:00:00Z")
        (self.weekly / versions[3] / "farm.webp").unlink()
        (self.weekly / versions[4] / "farm.mp4").write_bytes(b"")
        for index, changes in (
            (5, {"videos": {"farm": "https://other.invalid/other.mp4"}}),
            (6, {"productCode": "EGG-OTHER"}),
            (7, {"createdAt": "no date"}),
            (8, {"version": versions[0]}),
        ):
            path = self.weekly / versions[index] / "manifest.json"
            path.write_text(json.dumps({**json.loads(path.read_text()), **changes}))
        page = report_page.render_report("EGG-0001", {})
        self.assertIn(versions[0], page)
        self.assertEqual(page.count("data-posted="), 1)
        for version in versions[1:]:
            self.assertNotIn(version, page)
        (self.weekly / versions[0] / "manifest.json").write_text("{")
        (self.weekly / versions[1] / "farm.mp4").unlink()
        (self.weekly / versions[1] / "farm.mp4").symlink_to(self.release / "farm.mp4")
        page = report_page.render_report("EGG-0001", {})
        self.assertNotIn("data-posted=", page)
        self.assertIn('aria-labelledby="archive-title" hidden', page)

    def test_archive_legacy_clip_and_its_poster_must_both_exist(self):
        self.manifest["archive"] = ["2026-11-05-legacy"]
        self.write_manifest()
        (self.root / "videos").mkdir()
        (self.root / "assets").mkdir()
        (self.root / "videos/jcr-farm-web-20261105.mp4").write_bytes(b"clip")
        self.assertNotIn("data-posted=", report_page.render_report("EGG-0001", {}))
        (self.root / "assets/jcr-farm-poster-v2.webp").write_bytes(b"poster")
        page = report_page.render_report("EGG-0001", {})
        self.assertIn('data-posted="2026-11-05"', page)
        self.assertIn('href="?video=2026-11-05-legacy#farm-video"', page)
        selected = report_page.render_report("EGG-0001", {}, video="2026-11-05-legacy")
        self.assertIn('<source src="/videos/jcr-farm-web-20261105.mp4"', selected)
        self.assertIn('class="video-analysis" hidden', selected)
        self.assertNotIn(self.manifest['analysisUrl'], selected)

    def test_archive_selection_binds_media_story_chart_and_moments_together(self):
        version = "2026-11-09-aaaaaaaaaaaa"
        directory = self.archived(version, "b", "2026-11-09T09:00:00Z")
        clip = json.loads(json.dumps(self.manifest).replace(self.version, version))
        clip.update(sourceSha256="b" * 64, week="2026-11-09", createdAt="2026-11-09T09:00:00Z")
        for url in [*clip["videos"].values(), *clip["posters"].values(), *(item["url"] for item in clip["moments"])]:
            (directory / Path(url).name).write_bytes(b"archived asset")
        (directory / "manifest.json").write_text(json.dumps(clip))
        (directory / "analysis.json").write_text(json.dumps({**self.analysis, "version": version}))
        self.manifest.update(sourceSha256="a" * 64, archive=[version])
        self.write_manifest()
        story = {"version": version, "heading": "마당 영상", "body": "닭이 마당으로 걸어와요.",
                 "preview": "마당 왼쪽에 <흰 닭>이 보여요.", "comparison": "나중에 더 많이 움직여요.",
                 "start": 1.25, "button": "흰 닭 보기", "scenes": ["발판 위", "마당 <왼쪽>", "울타리 곁"]}
        self.context_path.write_text(json.dumps({"by_source": {
            "b"*64: {"story": story}, "a"*64: {"story": {"version": self.version, "heading": "오늘", "body": "최신 장면이에요."}}
        }}))
        main = report_page.render_report("EGG-0001", {})
        self.assertIn("마당 왼쪽에 &lt;흰 닭&gt;이 보여요.", main)
        self.assertLess(main.index('id="video-panel"'), main.index('id="past-videos"'))
        self.assertLess(main.index('class="moment-grid"'), main.index('id="past-videos"'))
        selected = report_page.render_report("EGG-0001", {}, video=version)
        self.assertIn(f'<source src="{clip["videos"]["farm"]}"', selected)
        self.assertIn('data-highlight="1.25"', selected)
        self.assertIn('aria-current="true"', selected)
        self.assertIn('마당 &lt;왼쪽&gt;', selected)
        for value in (story["body"], story["button"], story["comparison"], clip["analysisUrl"],
                      *clip["videos"].values(), *clip["posters"].values(), *(m["url"] for m in clip["moments"])):
            self.assertIn(value, selected)
        self.assertNotIn(self.manifest["analysisUrl"], selected)
        self.assertNotIn("실내에서 지내기도", selected)
        self.assertNotIn("archive-dialog", selected)
        (directory / "analysis.json").write_text(json.dumps({**self.analysis, "version": self.version}))
        broken = report_page.render_report("EGG-0001", {}, video=version)
        self.assertIn(story["body"], broken)
        self.assertIn('class="video-analysis" hidden', broken)
        self.assertNotIn("analysis.json", broken)
        for invalid in ('../' + version, "2026-11-09-bbbbbbbbbbbb", "<script>"):
            self.assertEqual(report_page.render_report("EGG-0001", {}, video=invalid), main)

    def test_generated_text_follows_a_video_into_the_archive(self):
        version = "2026-11-09-111111111111"
        folder = self.archived(version, "f", "2026-11-09T19:30:00Z")
        path = folder / "manifest.json"
        clip = json.loads(path.read_text())
        clip["story"] = {"model":"test", "heading":"횃대 위", "body":"닭이 보여요. 나란히 앉아 있어요.", "watch_for":"발끝을 봐요."}
        path.write_text(json.dumps(clip))
        self.manifest["archive"] = [version]
        self.write_manifest()
        page = report_page.render_report("EGG-0001", {})
        self.assertIn('<span class="archive-preview">닭이 보여요.</span>', page)
        previous = report_page.render_report("EGG-0001", {}, video=version)
        self.assertIn('id="video-insight-title">횃대 위', previous)
        self.assertIn('나란히 앉아 있어요.', previous)
        self.assertIn('발끝을 봐요.', previous)
        self.assertIn('2026년 11월 10일', previous)

    def test_store_links_open_the_correct_product_for_each_quantity(self):
        base = 'https://smartstore.naver.com/i4ran/products/'
        products = [(15, 13500, '13947726677'), (20, 17900, '13947726708'),
                    (30, 22900, '13947726742'), (60, 39900, '13947726782')]
        with patch.dict('os.environ', {}, clear=True):
            page = report_page.render_report('EGG-0001', {})
        for quantity, price, product in products:
            self.assertIn(f'class="shop-option" href="{base}{product}"', page)
            self.assertIn(f'<span class="shop-option-count">{quantity}구</span>', page)
            self.assertIn(f'<strong class="shop-option-price">{price:,}원</strong>', page)
        for shortcut in ('header-shop', 'floating-shop'):
            self.assertIn(f'class="{shortcut}" href="#shop"', page)
        self.assertNotIn('충남 홍성산', page)
        self.assertIn('/assets/farm-friends/parcel.webp', page)
        self.assertNotIn('egg-trays.webp', page)
        self.assertNotIn('i4ran-store-eggs-', page)
        self.assertNotIn('온라인 판매 준비 중', page)

    def test_mascots_stay_visible_without_question_bubbles(self):
        page = report_page.render_report('EGG-0001', {})
        for name in ('farm-friend', 'chart-friend', 'cert-friend', 'shop-image'):
            self.assertIn(f'<img class="friend {name}"', page)
        self.assertNotIn('<details class="friend', page)
        self.assertNotIn('하루에 두 알씩', page)
        self.assertNotIn('chart-question', page)
        self.assertIn('id="analysis-detail"', page)
        self.assertEqual(page.count('class="cert-card"'), 4)
        for note in ('무료배송', '배송일', '수원여자대학교', '식품 분석 기준', '(일반 계란 대비)'):
            self.assertNotIn(note, page)
        self.assertIn('일반 계란보다', page)
        self.assertIn('칼슘은 <strong>8%</strong> 많고', page)
        self.assertIn('콜레스테롤은 <strong>23%</strong> 적어요', page)

    def test_hero_effects_do_not_override_other_animations(self):
        assets = Path(__file__).resolve().parents[1] / "static" / "assets"
        def keyframes(file):
            return set(re.findall(r"@keyframes\s+([\w-]+)", (assets / file).read_text()))
        hero = keyframes("mascots.css")
        self.assertIn("mascot-spark", hero)
        self.assertFalse(hero & keyframes("jcr-app-v2-20261105.css"))

    def test_complete_portrait_release_replaces_all_initial_urls_and_moments(self):
        data = report_page.build_report_data('EGG-0001')
        self.assertEqual(data['videoUrl'], self.manifest['videos']['farm'])
        page = report_page.render_report('EGG-0001', {})
        self.assertIn('540 / 960', page)
        self.assertIn(self.manifest['videos']['farm'], page)
        self.assertIn(self.manifest['posters']['farm'], page)
        self.assertIn('data-seek="1.75"', page)
        self.assertIn('11월 16일', page)
        self.assertNotIn('jcr-farm-web-20261105.mp4', page)
        self.assertNotIn('data-seek="17"', page)

    def test_missing_one_annotation_falls_back_as_one_bundle(self):
        (self.release / 'density.mp4').unlink()
        self.assertIsNone(report_page._weekly_video('EGG-0001'))
        page = report_page.render_report('EGG-0001', {})
        self.assertIn('/videos/jcr-farm-web-20261105.mp4', page)
        self.assertNotIn(self.url, page)
        self.assertIn('data-seek="17"', page)

    def test_invalid_urls_and_symlinked_releases_are_rejected(self):
        original = deepcopy(self.manifest)
        for invalid in ('https://other.invalid/a.mp4', f'{self.url}/../outside.mp4', f'{self.url}/%2e%2e/a.mp4'):
            self.manifest = deepcopy(original)
            self.manifest['videos']['farm'] = invalid
            self.write_manifest()
            self.assertIsNone(report_page._weekly_video('EGG-0001'))
        self.manifest = original
        self.write_manifest()
        outside = self.root / 'outside'
        self.release.rename(outside)
        self.release.symlink_to(outside, target_is_directory=True)
        self.assertIsNone(report_page._weekly_video('EGG-0001'))

    def test_corrupted_or_inconsistent_analysis_does_not_activate(self):
        original = deepcopy(self.analysis)
        for invalid in (99, -1, float('nan')):
            self.analysis = deepcopy(original)
            self.analysis['summary']['peakTime'] = invalid
            self.write_analysis()
            self.assertIsNone(report_page._weekly_video('EGG-0001'))
        self.analysis = deepcopy(original)
        self.analysis['frames'][0]['t'] = -0.5
        self.write_analysis()
        self.assertIsNone(report_page._weekly_video('EGG-0001'))
        self.analysis = deepcopy(original)
        self.analysis['duration'] = 3
        self.write_analysis()
        self.assertIsNone(report_page._weekly_video('EGG-0001'))

    def test_other_products_and_private_candidate_do_not_activate(self):
        self.assertIsNone(report_page._weekly_video('EGG-OTHER'))
        self.manifest_path.rename(self.root / 'candidate.json')
        self.assertIsNone(report_page._weekly_video('EGG-0001'))

    def test_numeric_duration_is_normalized_before_rendering(self):
        self.manifest['duration'] = '2.0'
        self.write_manifest()
        self.assertIn('2초 영상', report_page.render_report('EGG-0001', {}))

    def test_full_source_media_uses_a_wide_player_without_padding(self):
        page = report_page.render_report('EGG-0001', {})
        self.assertIn('class="video-frame"', page)
        self.assertIn('style="--video-aspect:16 / 9"', page)
        self.assertNotIn('video-backdrop', page)
        self.assertNotIn('video-viewing-tip', page)
        self.assertIn(self.manifest['videos']['farm'], page)
        self.assertNotIn('is-portrait', page)

    def test_farm_notice_applies_only_to_the_video_it_describes(self):
        self.manifest['sourceSha256'] = 'a' * 64
        self.write_manifest()
        self.context_path.write_text(json.dumps({
            'source_sha256': 'a' * 64,
            'indoor_notice': {'heading': '이 영상의 안내', 'body': '농장에서 확인한 이번 영상의 사육 이유'},
        }))
        page = report_page.render_report('EGG-0001', {})
        self.assertIn('농장에서 확인한 이번 영상의 사육 이유', page)
        self.manifest['sourceSha256'] = 'b' * 64
        self.write_manifest()
        page = report_page.render_report('EGG-0001', {})
        self.assertNotIn('농장에서 확인한 이번 영상의 사육 이유', page)
        self.assertIn('실내에서 지내기도 하나요?', page)

    def test_unbound_or_malformed_notice_keeps_general_guidance(self):
        for context in ({'indoor_notice': {'heading': '실내 단정', 'body': '이 영상에 적용하면 안 되는 설명'}}, ['wrong format']):
            self.context_path.write_text(json.dumps(context))
            page = report_page.render_report('EGG-0001', {})
            self.assertNotIn('이 영상에 적용하면 안 되는 설명', page)
            self.assertIn('실내에서 지내기도 하나요?', page)

    def test_reviewed_story_stays_with_the_matching_video_bundle(self):
        source = 'a' * 64
        self.manifest['sourceSha256'] = source
        self.manifest['story'] = {
            'model': 'qwen3-vl:4b',
            'heading': '촬영된 닭들의 모습이에요',
            'body': '닭들이 영상에 보여요.',
            'watch_for': '화면 가운데를 함께 봐요.',
        }
        self.write_manifest()
        story = {
            'version': self.version,
            'heading': '닭들이 사료통 옆을 오갔어요',
            'body': '발판 <아래>도 보여요.',
            'watch_for': '발판 위와 아래를 살펴봐요.',
            'note': '사료통 곁에 있는 닭들을 골라 보여 줘요.',
        }
        self.context_path.write_text(json.dumps({'by_source': {source: {'story': story}}}))
        page = report_page.render_report('EGG-0001', {})
        self.assertIn('data-story="reviewed"', page)
        self.assertIn(story['heading'], page)
        self.assertIn('발판 &lt;아래&gt;도 보여요.', page)
        self.assertIn(story['watch_for'], page)
        self.assertIn(story['note'], page)
        self.assertNotIn(self.manifest['story']['heading'], page)

        for wrong_source, wrong_version in [('b' * 64, self.version), (source, 'another-release')]:
            self.context_path.write_text(json.dumps({'by_source': {
                wrong_source: {'story': {**story, 'version': wrong_version}},
            }}))
            page = report_page.render_report('EGG-0001', {})
            self.assertIn('data-story="generated"', page)
            self.assertIn(self.manifest['story']['heading'], page)
            self.assertNotIn(story['heading'], page)

    def test_generated_story_must_be_complete_and_escapes_public_text(self):
        story = {
            'model': 'qwen3-vl:4b',
            'heading': '닭들이 사료통 옆을 지나가요',
            'body': '영상에서 본 내용이에요.',
            'watch_for': '화면 <가운데>를 살펴봐요.',
        }
        self.manifest['story'] = story
        self.write_manifest()
        page = report_page.render_report('EGG-0001', {})
        self.assertIn('data-story="generated"', page)
        self.assertIn('화면 &lt;가운데&gt;를 살펴봐요.', page)
        self.assertNotIn('인공지능이 영상의 장면을 살펴보고 쓴 글이에요.', page)

        for candidate in (None, {**story, 'watch_for': None}, {**story, 'body': '닭' * 361}):
            self.manifest['story'] = candidate
            self.write_manifest()
            page = report_page.render_report('EGG-0001', {})
            self.assertIn('data-story="fallback"', page)
            self.assertIn('농장의 한때', page)
            self.assertIn(self.manifest['videos']['farm'], page)
            self.assertNotIn(story['heading'], page)

    def test_measured_movement_is_the_main_story_when_no_draft_passes(self):
        movement = '영상 중간에 움직임이 줄었다가 뒤쪽에서 다시 많아졌어요.'
        self.manifest['movementNote'] = movement
        self.write_manifest()
        page = report_page.render_report('EGG-0001', {})
        self.assertIn('data-story="measured"', page)
        self.assertIn(f'id="video-insight-description">{movement}', page)
        self.assertNotIn('영상의 앞, 가운데, 뒤를 나눠 닭들의 움직임을 비교했어요.', page)


if __name__ == '__main__':
    unittest.main()
