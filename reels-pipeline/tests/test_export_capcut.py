import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "export_capcut.py"
spec = importlib.util.spec_from_file_location("export_capcut", SCRIPT)
export_capcut = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = export_capcut
spec.loader.exec_module(export_capcut)


class FakeTimerange:
    def __init__(self, start, duration):
        self.start = start
        self.duration = duration


class FakeVideoSegment:
    def __init__(self, path, timerange):
        self.path = path
        self.timerange = timerange

    def add_transition(self, transition):
        self.transition = transition


class FakeTextSegment:
    def __init__(self, text, timerange):
        self.text = text
        self.timerange = timerange


class FakeAudioMaterial:
    def __init__(self, path):
        self.path = path
        self.duration = 1_000_000


class FakeAudioSegment:
    def __init__(self, material, timerange, volume=None):
        self.material = material
        self.timerange = timerange
        self.volume = volume


class FakeScriptFile:
    omit_paths = False
    on_dump = None

    def __init__(self, width, height, fps):
        self.width = width
        self.height = height
        self.fps = fps
        self.tracks = []
        self.segments = []

    def add_track(self, track_type, name):
        self.tracks.append((track_type, name))

    def add_segment(self, segment, track):
        self.segments.append((track, segment))

    def dump(self, path):
        if type(self).on_dump is not None:
            type(self).on_dump()
        materials = []
        texts = []
        for track, segment in self.segments:
            if isinstance(segment, FakeVideoSegment):
                materials.append({"track": track, "path": segment.path})
            elif isinstance(segment, FakeAudioSegment):
                materials.append({"track": track, "path": segment.material.path})
            elif isinstance(segment, FakeTextSegment):
                texts.append({"track": track, "text": segment.text})
        if self.omit_paths:
            materials = [{"track": item["track"]} for item in materials]
        Path(path).write_text(
            json.dumps({"materials": materials, "texts": texts}, ensure_ascii=False),
            encoding="utf-8",
        )


def fake_cc():
    return SimpleNamespace(
        ScriptFile=FakeScriptFile,
        TrackType=SimpleNamespace(video="video", text="text", audio="audio"),
        TransitionType=SimpleNamespace(Flash="flash"),
        Timerange=FakeTimerange,
        VideoSegment=FakeVideoSegment,
        TextSegment=FakeTextSegment,
        AudioMaterial=FakeAudioMaterial,
        AudioSegment=FakeAudioSegment,
    )


class ExportCapCutTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.asset_root = self.base / "public"
        self.asset_root.mkdir()
        self.out_parent = self.base / "drafts"
        self.out_parent.mkdir()
        self.out = self.out_parent / "dummy"
        FakeScriptFile.omit_paths = False
        FakeScriptFile.on_dump = None
        self.addCleanup(setattr, FakeScriptFile, "on_dump", None)

    def write_asset(self, ref, content):
        path = self.asset_root / ref
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        return path

    def make_existing_draft(self):
        self.out.mkdir()
        sentinel = self.out / "sentinel.txt"
        sentinel.write_text("정상 draft", encoding="utf-8")
        (self.out / export_capcut.EXPORTER_MARKER).write_text(
            json.dumps({"exporter": export_capcut.EXPORTER_ID, "version": 1}),
            encoding="utf-8",
        )
        return sentinel

    def assert_existing_draft_preserved(self, sentinel):
        self.assertEqual(sentinel.read_text(encoding="utf-8"), "정상 draft")
        leftovers = [
            path.name
            for path in self.out_parent.iterdir()
            if path.name.startswith(".dummy.")
        ]
        self.assertEqual(leftovers, [])

    def project(self, scenes, **extra):
        return {"id": "dummy", "scenes": scenes, **extra}

    def test_same_filename_different_content_and_final_absolute_paths(self):
        self.write_asset("a/cover.png", b"first-cover")
        self.write_asset("b/cover.png", b"second-cover")
        self.write_asset("clip.mp4", b"clip")
        self.write_asset("bgm/theme.wav", b"wav")
        sentinel = self.make_existing_draft()

        result = export_capcut.export_project(
            self.project(
                [
                    {
                        "dur": 2,
                        "caption": "첫 번째 한글 자막",
                        "media": {"src": "a/cover.png"},
                    },
                    {
                        "dur": 2,
                        "caption": "두 번째 한글 자막",
                        "media": {"src": "b/cover.png"},
                    },
                    {
                        "dur": 3,
                        "caption": "클립 장면",
                        "media": {"src": "clip.mp4"},
                    },
                ],
                bgm="bgm/theme.wav",
            ),
            self.out,
            asset_root=self.asset_root,
            cc=fake_cc(),
            source_name="dummy.json",
            replace_existing=True,
        )

        self.assertEqual(result, self.out.resolve())
        self.assertFalse(sentinel.exists(), "성공 시 기존 draft는 새 draft로 교체돼야 한다")

        draft = json.loads((self.out / "draft_content.json").read_text(encoding="utf-8"))
        material_paths = [item["path"] for item in draft["materials"]]
        self.assertEqual(len(material_paths), 4)
        self.assertEqual(len(set(material_paths)), 4)
        for material_path in material_paths:
            path = Path(material_path)
            self.assertTrue(path.is_absolute())
            self.assertTrue(path.is_relative_to(self.out.resolve() / "assets"))
            self.assertTrue(path.is_file())
            self.assertNotIn(".dummy.tmp-", material_path)

        staged_contents = {
            path.read_bytes() for path in (self.out / "assets").iterdir()
        }
        self.assertEqual(
            staged_contents,
            {b"first-cover", b"second-cover", b"clip", b"wav"},
        )
        cover_names = [
            Path(path).name for path in material_paths if Path(path).suffix == ".png"
        ]
        self.assertEqual(len(set(cover_names)), 2)
        self.assertTrue(all(name.startswith("cover-") for name in cover_names))

        captions = [
            item["text"] for item in draft["texts"] if item["track"] == "caption"
        ]
        self.assertEqual(
            captions,
            ["첫 번째 한글 자막", "두 번째 한글 자막", "클립 장면"],
        )

    def test_rejects_paths_escaping_asset_root_and_preserves_existing_draft(self):
        outside = self.base / "secret.png"
        outside.write_bytes(b"secret")
        self.write_asset("inside.png", b"inside")
        os.symlink(outside, self.asset_root / "escape.png")
        sentinel = self.make_existing_draft()

        bad_refs = [
            str(outside),
            "../secret.png",
            "a/../../secret.png",
            "escape.png",
            r"C:\Users\lee\secret.png",
        ]
        for ref in bad_refs:
            with self.subTest(ref=ref):
                with self.assertRaises(export_capcut.AssetExportError):
                    export_capcut.export_project(
                        self.project(
                            [
                                {
                                    "dur": 1,
                                    "caption": "차단",
                                    "media": {"src": ref},
                                }
                            ]
                        ),
                        self.out,
                        asset_root=self.asset_root,
                        cc=fake_cc(),
                        replace_existing=True,
                    )
                self.assert_existing_draft_preserved(sentinel)

    def test_missing_media_and_sfx_traversal_preserve_existing_draft(self):
        self.write_asset("inside.png", b"inside")
        sentinel = self.make_existing_draft()

        projects = [
            self.project(
                [{"dur": 1, "caption": "누락", "media": {"src": "missing.png"}}]
            ),
            self.project(
                [
                    {
                        "dur": 1,
                        "caption": "효과음",
                        "media": {"src": "inside.png"},
                        "sfx": [{"at": 0, "name": "../../secret"}],
                    }
                ]
            ),
            self.project(
                [{"dur": 1, "caption": "BGM", "media": {"src": "inside.png"}}],
                bgm="../secret.wav",
            ),
        ]
        for project in projects:
            with self.subTest(project=project):
                with self.assertRaises(export_capcut.AssetExportError):
                    export_capcut.export_project(
                        project,
                        self.out,
                        asset_root=self.asset_root,
                        cc=fake_cc(),
                        replace_existing=True,
                    )
                self.assert_existing_draft_preserved(sentinel)

    def test_symlink_to_inside_asset_root_is_allowed(self):
        target = self.write_asset("real/cover.png", b"cover")
        os.symlink(target, self.asset_root / "linked-cover.png")

        export_capcut.export_project(
            self.project(
                [
                    {
                        "dur": 1,
                        "caption": "내부 링크",
                        "media": {"src": "linked-cover.png"},
                    }
                ]
            ),
            self.out,
            asset_root=self.asset_root,
            cc=fake_cc(),
        )

        staged = list((self.out / "assets").iterdir())
        self.assertEqual(len(staged), 1)
        self.assertEqual(staged[0].read_bytes(), b"cover")

    def test_unrewritable_draft_paths_fail_without_replacing_existing(self):
        self.write_asset("cover.png", b"cover")
        sentinel = self.make_existing_draft()
        FakeScriptFile.omit_paths = True

        with self.assertRaisesRegex(
            export_capcut.AssetExportError, "최종 경로로 재작성"
        ):
            export_capcut.export_project(
                self.project(
                    [
                        {
                            "dur": 1,
                            "caption": "경로 누락",
                            "media": {"src": "cover.png"},
                        }
                    ]
                ),
                self.out,
                asset_root=self.asset_root,
                cc=fake_cc(),
                replace_existing=True,
            )

        self.assert_existing_draft_preserved(sentinel)

    def test_unrelated_existing_folder_is_never_replaced(self):
        self.write_asset("cover.png", b"cover")
        unrelated = self.out_parent / "unrelated"
        unrelated.mkdir()
        note = unrelated / "unrelated-note.txt"
        note.write_text("사용자 파일", encoding="utf-8")
        project = self.project(
            [{"dur": 1, "caption": "자막", "media": {"src": "cover.png"}}]
        )
        for replace in (False, True):
            with self.subTest(replace_existing=replace):
                with self.assertRaises(export_capcut.AssetExportError):
                    export_capcut.export_project(
                        project, unrelated,
                        asset_root=self.asset_root, cc=fake_cc(),
                        replace_existing=replace,
                    )
                self.assertEqual(note.read_text(encoding="utf-8"), "사용자 파일")

    def test_existing_exporter_draft_requires_explicit_replace(self):
        self.write_asset("cover.png", b"cover")
        sentinel = self.make_existing_draft()
        project = self.project(
            [{"dur": 1, "caption": "자막", "media": {"src": "cover.png"}}]
        )
        with self.assertRaises(export_capcut.AssetExportError):
            export_capcut.export_project(
                project, self.out,
                asset_root=self.asset_root, cc=fake_cc(),
            )
        self.assert_existing_draft_preserved(sentinel)

    def test_invalid_bgm_values_fail_and_preserve_existing_draft(self):
        self.write_asset("inside.png", b"inside")
        sentinel = self.make_existing_draft()
        bad_bgms = [
            "../outside.png",
            "../secret.wav",
            "bgm/cover.png",
            "Merry Christmas (인스타 음원 라이브러리에서 부착)",
            "",
            123,
            {"mode": "sometimes"},
        ]
        for bgm in bad_bgms:
            with self.subTest(bgm=bgm):
                with self.assertRaises(export_capcut.AssetExportError):
                    export_capcut.export_project(
                        self.project(
                            [{"dur": 1, "caption": "자막",
                              "media": {"src": "inside.png"}}],
                            bgm=bgm,
                        ),
                        self.out,
                        asset_root=self.asset_root, cc=fake_cc(),
                        replace_existing=True,
                    )
                self.assert_existing_draft_preserved(sentinel)

    def test_bgm_unused_settings_are_explicit_and_recorded(self):
        self.write_asset("inside.png", b"inside")
        for index, bgm in enumerate(
            [None, {"mode": "none"}, {"mode": "external", "note": "인스타 부착"}]
        ):
            with self.subTest(bgm=bgm):
                out = self.out_parent / f"nobgm-{index}"
                export_capcut.export_project(
                    self.project(
                        [{"dur": 1, "caption": "자막",
                          "media": {"src": "inside.png"}}],
                        bgm=bgm,
                    ),
                    out,
                    asset_root=self.asset_root, cc=fake_cc(),
                )
                meta = json.loads(
                    (out / "draft_meta_info.json").read_text(encoding="utf-8")
                )
                self.assertEqual(meta["bgm"]["mode"], "none")
                self.assertTrue((out / export_capcut.EXPORTER_MARKER).is_file())

    def test_media_without_src_fails(self):
        sentinel = self.make_existing_draft()
        for media in [{}, {"src": ""}, "cover.png"]:
            with self.subTest(media=media):
                with self.assertRaises(export_capcut.AssetExportError):
                    export_capcut.export_project(
                        self.project(
                            [{"dur": 1, "caption": "자막", "media": media}]
                        ),
                        self.out,
                        asset_root=self.asset_root, cc=fake_cc(),
                        replace_existing=True,
                    )
                self.assert_existing_draft_preserved(sentinel)

    def test_folder_created_during_render_is_preserved(self):
        # 초기 검증 시 없던 출력 폴더가 생성 도중 생기면, 기본값과
        # 명시적 교체 옵션 모두에서 그 폴더를 삭제하지 않아야 한다.
        self.write_asset("cover.png", b"cover")
        project = self.project(
            [{"dur": 1, "caption": "자막", "media": {"src": "cover.png"}}]
        )
        for replace in (False, True):
            with self.subTest(replace_existing=replace):
                out = self.out_parent / f"raced-{replace}"

                def create_user_folder(out=out):
                    out.mkdir()
                    (out / "user-note.txt").write_text(
                        "생성 도중 생긴 사용자 파일", encoding="utf-8"
                    )

                FakeScriptFile.on_dump = create_user_folder
                with self.assertRaisesRegex(
                    export_capcut.AssetExportError, "생성 도중 출력 위치가 새로"
                ):
                    export_capcut.export_project(
                        project, out,
                        asset_root=self.asset_root, cc=fake_cc(),
                        replace_existing=replace,
                    )
                self.assertEqual(
                    (out / "user-note.txt").read_text(encoding="utf-8"),
                    "생성 도중 생긴 사용자 파일",
                )
                leftovers = [
                    path.name
                    for path in self.out_parent.iterdir()
                    if path.name.startswith(f".raced-{replace}.")
                ]
                self.assertEqual(leftovers, [])

    def test_owned_draft_swapped_during_render_is_preserved(self):
        # 교체가 허용된 기존 draft가 생성 도중 다른 폴더로 바뀌면
        # 동일성 검사가 이를 잡아 새 폴더를 삭제하지 않아야 한다.
        import shutil

        self.write_asset("cover.png", b"cover")
        self.make_existing_draft()

        def swap_folder():
            shutil.rmtree(self.out)
            self.out.mkdir()
            (self.out / "user-note.txt").write_text(
                "바뀐 폴더의 사용자 파일", encoding="utf-8"
            )

        FakeScriptFile.on_dump = swap_folder
        with self.assertRaisesRegex(
            export_capcut.AssetExportError, "폴더가 바뀌었습니다"
        ):
            export_capcut.export_project(
                self.project(
                    [{"dur": 1, "caption": "자막",
                      "media": {"src": "cover.png"}}]
                ),
                self.out,
                asset_root=self.asset_root, cc=fake_cc(),
                replace_existing=True,
            )
        self.assertEqual(
            (self.out / "user-note.txt").read_text(encoding="utf-8"),
            "바뀐 폴더의 사용자 파일",
        )

    def test_truncated_hash_collision_is_not_silently_reused(self):
        self.write_asset("a/cover.png", b"first")
        self.write_asset("b/cover.png", b"second")
        temp_assets = self.base / "temp-assets"
        temp_assets.mkdir()
        stager = export_capcut.AssetStager(
            self.asset_root,
            temp_assets,
            self.out / "assets",
        )
        digests = {
            "first": "a" * 16 + "1" * 48,
            "second": "a" * 16 + "2" * 48,
        }

        def fake_sha256(path):
            return digests[Path(path).read_bytes().decode()]

        with mock.patch.object(export_capcut, "_sha256_file", side_effect=fake_sha256):
            stager.stage("a/cover.png", "첫 장면")
            with self.assertRaisesRegex(
                export_capcut.AssetExportError, "고유명 충돌"
            ):
                stager.stage("b/cover.png", "둘째 장면")


if __name__ == "__main__":
    unittest.main()
