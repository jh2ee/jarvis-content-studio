#!/usr/bin/env python3
"""dot 독립 변형 6건 회귀 테스트 (2026-12-31 PR #16 검수).

1. ID 따옴표 삽입  2. ease_in_out->linear 변환  3. fade 무시
4. manifest gain -12dB 무시  5. fixture skip 후 없는 파일 링크
6. GSAP 해시 불일치 복사 허용
실행: python3 -m unittest test_hyperframes_adapter -v  (poc-ab 폴더에서)
"""
import copy
import json
import pathlib
import tempfile
import unittest

import hyperframes_adapter as adapter

HERE = pathlib.Path(__file__).resolve().parent
BASE = json.loads((HERE / "out" / "manifest-rev-poc-0004.json").read_text())


class AdapterGateTest(unittest.TestCase):
    def build(self, manifest, audio_volume=1.0):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        mpath = pathlib.Path(tmp.name) / "manifest.json"
        mpath.write_text(json.dumps(manifest, ensure_ascii=False))
        out = pathlib.Path(tmp.name) / "out"
        summary = adapter.build(str(mpath), str(out), audio_volume)
        return out, summary

    def build_rejected(self, manifest):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        mpath = pathlib.Path(tmp.name) / "manifest.json"
        mpath.write_text(json.dumps(manifest, ensure_ascii=False))
        out = pathlib.Path(tmp.name) / "out"
        with self.assertRaises(SystemExit):
            adapter.build(str(mpath), str(out), 1.0)
        # 거부 시 부분 산출물(index.html/링크)을 남기지 않는다
        self.assertFalse((out / "index.html").exists())
        return out

    def test_current_dummy_input_still_builds(self):
        out, summary = self.build(copy.deepcopy(BASE), audio_volume=2.525)
        self.assertEqual(summary["clips"], 18)
        self.assertEqual(len(summary["tweens"]), 4)
        self.assertEqual(summary["audio_tracks"],
                         [{"id": "voice-main", "gain_db": 0, "volume": 2.525}])
        self.assertTrue(summary["transitions"][0]["mode"]
                        .startswith("overlap crossfade"))
        self.assertEqual(summary["transitions"][0]["outgoing_track"], "s1-top")
        self.assertTrue((out / "vendor" / "gsap.min.js").is_file())
        html_text = (out / "index.html").read_text()
        # 이전 트랙이 300ms 연장돼 겹치고, 자막은 하단 앵커(bottom:394px)라
        # 긴 자막이 여러 줄로 감겨도 위로 자라 safe-zone을 침범하지 않는다
        self.assertIn('id="s1-top"', html_text)
        self.assertIn('data-duration="6.3"', html_text)
        self.assertIn("bottom:394px", html_text)
        self.assertIn("padding:0 90px", html_text)
        self.assertNotIn("top:1440px", html_text)
        self.assertNotIn("top:1660px", html_text)
        self.assertEqual(summary["caption_layout"]["bottom_reserve_px"], 394)
        self.assertEqual(summary["caption_layout"]["anchor"], "bottom")
        self.assertEqual(summary["caption_layout"]["side_padding_px"], 90)
        # manifest -> composition 해시 연결이 summary에 남는다
        import hashlib
        self.assertEqual(
            summary["index_html_sha256"],
            hashlib.sha256((out / "index.html").read_bytes()).hexdigest())
        self.assertRegex(summary["manifest_sha256"], r"^[0-9a-f]{64}$")

    def test_1_id_with_quote_rejected(self):
        m = copy.deepcopy(BASE)
        m["scenes"][0]["tracks"][0]["id"] = 's1-top" onload="alert(1)'
        self.build_rejected(m)
        m = copy.deepcopy(BASE)
        m["captions"][0]["id"] = 'c1"><script>alert(1)</script>'
        self.build_rejected(m)

    def test_2_ease_in_out_maps_to_power2_inout_not_linear(self):
        m = copy.deepcopy(BASE)
        # s2-top scale keyframe 두 번째의 interpolation을 ease_in_out으로
        m["scenes"][1]["tracks"][0]["keyframes"][1]["interpolation"] = "ease_in_out"
        out, summary = self.build(m)
        scale_tween = [t for t in summary["tweens"] if "scale" in t][0]
        self.assertIn('ease:"power2.inOut"', scale_tween)
        self.assertNotIn('ease:"none"', scale_tween)

    def test_3_fade_is_implemented_not_ignored(self):
        m = copy.deepcopy(BASE)
        m["scenes"][1]["tracks"][0]["transition_in"] = {"type": "fade", "duration_ms": 300}
        out, summary = self.build(m)
        html_text = (out / "index.html").read_text()
        self.assertIn('id="fade-s2-top"', html_text)
        self.assertIn("background:#000", html_text)
        self.assertTrue(any("#fade-s2-top" in t for t in summary["tweens"]))
        self.assertEqual(summary["transitions"][0]["mode"], "fade-from-black overlay")

    def test_4_gain_db_applied_to_volume(self):
        m = copy.deepcopy(BASE)
        m["audio"]["tracks"][0]["gain_db"] = -12
        out, summary = self.build(m, audio_volume=1.0)
        # 10^(-12/20) = 0.251189...
        self.assertAlmostEqual(summary["audio_tracks"][0]["volume"], 0.251189, places=6)
        self.assertIn('data-volume="0.251189"', (out / "index.html").read_text())

    def test_5_fixture_asset_rejected_no_dangling_link(self):
        m = copy.deepcopy(BASE)
        for a in m["assets"]:
            if a["id"] == "top-screen":
                a["provenance"] = "fixture"
                a["origin"] = "fixture://top-screen"
        out = self.build_rejected(m)
        self.assertFalse((out / "assets" / "top-screen.mp4").exists())
        self.assertFalse(any(p.is_symlink() for p in out.rglob("*")) if out.exists() else False)

    def test_6_gsap_hash_mismatch_rejected_before_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = pathlib.Path(tmp) / "gsap.min.js"
            fake.write_text("/*! GSAP 3.15.0 */ tampered")
            original = adapter.GSAP_VENDOR
            adapter.GSAP_VENDOR = fake
            try:
                with self.assertRaises(SystemExit):
                    adapter.verify_gsap()
                mpath = pathlib.Path(tmp) / "manifest.json"
                mpath.write_text(json.dumps(BASE, ensure_ascii=False))
                out = pathlib.Path(tmp) / "out"
                with self.assertRaises(SystemExit):
                    adapter.build(str(mpath), str(out), 1.0)
                self.assertFalse((out / "index.html").exists())
                self.assertFalse((out / "vendor" / "gsap.min.js").exists())
            finally:
                adapter.GSAP_VENDOR = original

    def test_rebuild_into_same_out_dir(self):
        # 같은 out에 다시 빌드해도 되고, 자산은 심볼릭 링크가 아닌 실제 파일이다
        # (링크면 HyperFrames 렌더가 프로젝트 밖 미디어로 판정해 누락시킨다)
        out, _ = self.build(copy.deepcopy(BASE))
        self.assertFalse((out / "assets" / "top-screen.mp4").is_symlink())
        mpath = out.parent / "manifest.json"
        summary = adapter.build(str(mpath), str(out), 1.0)
        self.assertEqual(summary["clips"], 18)

    def test_unsupported_operations_rejected(self):
        m = copy.deepcopy(BASE)
        m["scenes"][1]["tracks"][0]["transition_in"] = {"type": "wipe", "duration_ms": 300}
        self.build_rejected(m)
        m = copy.deepcopy(BASE)
        m["scenes"][1]["tracks"][0]["keyframes"][1]["interpolation"] = "bounce"
        self.build_rejected(m)
        m = copy.deepcopy(BASE)
        m["assets"][0]["origin"] = "../outside.mp4"
        self.build_rejected(m)

    def test_7_newline_id_rejected_fullmatch(self):
        m = copy.deepcopy(BASE)
        m["scenes"][0]["tracks"][0]["id"] = "s1-top\n"
        self.build_rejected(m)

    def test_8_generated_caption_id_collision_rejected(self):
        m = copy.deepcopy(BASE)
        cap_id = m["captions"][0]["id"]
        m["scenes"][0]["tracks"][0]["id"] = f"cap-{cap_id}-w0"
        self.build_rejected(m)

    def test_9_hold_applies_first_value(self):
        m = copy.deepcopy(BASE)
        kfs = m["scenes"][1]["tracks"][0]["keyframes"]
        kfs[0].update({"property": "opacity", "value": 0.4, "interpolation": "hold"})
        kfs[1].update({"property": "opacity", "value": 0.9, "interpolation": "hold"})
        out, summary = self.build(m)
        sets = [t for t in summary["tweens"] if "tl.set" in t and "opacity" in t]
        self.assertTrue(any("opacity:0.4" in t for t in sets), sets)
        self.assertTrue(any("opacity:0.9" in t for t in sets), sets)

    def test_10_symlink_index_html_not_followed(self):
        import os
        with tempfile.TemporaryDirectory() as tmp:
            tmp = pathlib.Path(tmp)
            external = tmp / "external.txt"
            external.write_text("ORIGINAL")
            out = tmp / "out"
            mpath = tmp / "manifest.json"
            mpath.write_text(json.dumps(BASE, ensure_ascii=False))
            # 소유 마커가 있는 프로젝트 전용 폴더에서만 재빌드 교체가 허용된다
            adapter.build(str(mpath), str(out), 1.0)
            (out / "index.html").unlink()
            os.symlink(external, out / "index.html")
            adapter.build(str(mpath), str(out), 1.0)
            self.assertEqual(external.read_text(), "ORIGINAL")
            self.assertFalse((out / "index.html").is_symlink())
            self.assertIn("<!DOCTYPE html>", (out / "index.html").read_text())

    def test_11_reserved_output_origin_rejected(self):
        for reserved in ("index.html", "adapter-summary.json", "vendor/gsap.min.js", "vendor/other.js",
                         adapter.OWNERSHIP_MARKER):
            m = copy.deepcopy(BASE)
            m["assets"][0]["origin"] = reserved
            errors = adapter.adapter_gate(m, [])
            self.assertTrue(any("예약 경로" in e for e in errors), (reserved, errors))
            self.build_rejected(m)

    def test_12_symlink_parent_of_out_dir_rejected(self):
        import os
        with tempfile.TemporaryDirectory() as tmp:
            tmp = pathlib.Path(tmp)
            external = tmp / "external"
            external.mkdir()
            sentinel = external / "sentinel.txt"
            sentinel.write_text("ORIGINAL")
            link = tmp / "link"
            os.symlink(external, link)
            mpath = tmp / "manifest.json"
            mpath.write_text(json.dumps(BASE, ensure_ascii=False))
            with self.assertRaises(SystemExit):
                adapter.build(str(mpath), str(link / "out"), 1.0)
            self.assertEqual(sentinel.read_text(), "ORIGINAL")
            self.assertFalse((external / "out").exists())

    def test_13_staged_asset_hash_reverified(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = pathlib.Path(tmp)
            src = tmp / "src.bin"; src.write_bytes(b"asset-bytes")
            dst = tmp / "dst.bin"
            import hashlib
            good = hashlib.sha256(b"asset-bytes").hexdigest()
            adapter._copy_asset_verified(src, dst, good, "src.bin")
            self.assertEqual(dst.read_bytes(), b"asset-bytes")
            with self.assertRaises(SystemExit):
                adapter._copy_asset_verified(src, dst, "0" * 64, "src.bin")

    def test_14_atomic_replacement_removes_stale_and_keeps_external(self):
        import os
        with tempfile.TemporaryDirectory() as tmp:
            tmp = pathlib.Path(tmp)
            external = tmp / "external.txt"; external.write_text("ORIGINAL")
            out = tmp / "out"
            mpath = tmp / "manifest.json"
            mpath.write_text(json.dumps(BASE, ensure_ascii=False))
            adapter.build(str(mpath), str(out), 1.0)
            (out / "stale.txt").write_text("stale")
            (out / "index.html").unlink()
            os.symlink(external, out / "index.html")
            adapter.build(str(mpath), str(out), 1.0)
            self.assertFalse((out / "stale.txt").exists())
            self.assertEqual(external.read_text(), "ORIGINAL")
            self.assertIn("<!DOCTYPE html>", (out / "index.html").read_text())
            self.assertFalse(any(p.name.startswith(".hf-") for p in tmp.iterdir()))

    def test_15_unmanaged_existing_out_dir_rejected_sentinel_kept(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = pathlib.Path(tmp)
            out = tmp / "out"; out.mkdir()
            sentinel = out / "sentinel.txt"; sentinel.write_text("ORIGINAL")
            mpath = tmp / "manifest.json"
            mpath.write_text(json.dumps(BASE, ensure_ascii=False))
            with self.assertRaises(SystemExit):
                adapter.build(str(mpath), str(out), 1.0)
            self.assertEqual(sentinel.read_text(), "ORIGINAL")
            self.assertFalse((out / "index.html").exists())

    def test_16_wrong_or_invalid_ownership_marker_rejected(self):
        for marker_text in (
                json.dumps({"tool": "hyperframes_adapter", "marker_version": 1,
                            "project_id": "other-project"}),
                "not-json"):
            with tempfile.TemporaryDirectory() as tmp:
                tmp = pathlib.Path(tmp)
                out = tmp / "out"; out.mkdir()
                (out / adapter.OWNERSHIP_MARKER).write_text(marker_text)
                sentinel = out / "sentinel.txt"; sentinel.write_text("ORIGINAL")
                mpath = tmp / "manifest.json"
                mpath.write_text(json.dumps(BASE, ensure_ascii=False))
                with self.assertRaises(SystemExit):
                    adapter.build(str(mpath), str(out), 1.0)
                self.assertEqual(sentinel.read_text(), "ORIGINAL")

    def test_17_other_project_into_owned_out_dir_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = pathlib.Path(tmp)
            out = tmp / "out"
            mpath = tmp / "manifest.json"
            mpath.write_text(json.dumps(BASE, ensure_ascii=False))
            adapter.build(str(mpath), str(out), 1.0)
            before = (out / "index.html").read_text()
            other = copy.deepcopy(BASE)
            other["project"]["id"] = "other-project"
            mpath.write_text(json.dumps(other, ensure_ascii=False))
            with self.assertRaises(SystemExit):
                adapter.build(str(mpath), str(out), 1.0)
            self.assertEqual((out / "index.html").read_text(), before)

    def test_18_source_subpath_and_manifest_containing_out_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = pathlib.Path(tmp)
            mpath = tmp / "manifest.json"
            mpath.write_text(json.dumps(BASE, ensure_ascii=False))
            source_sub = HERE / "out-should-not-be-created"
            self.assertFalse(source_sub.exists())
            with self.assertRaises(SystemExit):
                adapter.build(str(mpath), str(source_sub), 1.0)
            self.assertFalse(source_sub.exists())
            # 소유 폴더라도 manifest가 그 안에 있으면 교체로 manifest가 사라지므로 거부
            out = tmp / "out"
            adapter.build(str(mpath), str(out), 1.0)
            inner_manifest = out / "manifest.json"
            inner_manifest.write_text(json.dumps(BASE, ensure_ascii=False))
            with self.assertRaises(SystemExit):
                adapter.build(str(inner_manifest), str(out), 1.0)
            self.assertTrue(inner_manifest.is_file())
            self.assertTrue((out / "index.html").is_file())


    def test_19_dissolve_without_overlap_partner_rejected(self):
        # 첫 장면 dissolve: 이전 장면이 없어 겹침 크로스페이드 불가
        m = copy.deepcopy(BASE)
        m["scenes"][0]["tracks"][0]["transition_in"] = {
            "type": "dissolve", "duration_ms": 300}
        self.build_rejected(m)
        # 이전 트랙 opacity keyframe과 충돌하면 fade-in으로 바꾸지 않고 거부
        m = copy.deepcopy(BASE)
        m["scenes"][0]["tracks"][0]["keyframes"] = [
            {"at_ms": 0, "interpolation": "linear",
             "property": "opacity", "value": 1.0},
            {"at_ms": 6000, "interpolation": "linear",
             "property": "opacity", "value": 0.5}]
        self.build_rejected(m)


class IntegratedExportTest(unittest.TestCase):
    def test_20_loudnorm_parse_rejects_silence_and_garbage(self):
        good = ('[Parsed_loudnorm_0] \n{\n"input_i" : "-10.95",'
                '"input_tp" : "-10.01","input_lra" : "0.00",'
                '"input_thresh" : "-20.95","target_offset" : "0.04"}')
        measured = adapter._parse_loudnorm_json(good)
        self.assertEqual(measured["input_i"], -10.95)
        with self.assertRaises(SystemExit):
            adapter._parse_loudnorm_json("no json here")
        silent = good.replace('"-10.95"', '"-inf"')
        with self.assertRaises(SystemExit):
            adapter._parse_loudnorm_json(silent)

    def test_21_export_normalized_real_ffmpeg(self):
        import shutil
        import subprocess
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            self.skipTest("ffmpeg 없음")
        with tempfile.TemporaryDirectory() as tmp:
            tmp = pathlib.Path(tmp)
            raw = tmp / "raw.mp4"
            # 큰 음량 사인파 + 더미 영상: 수동 명령 없이 export 한 번으로 보정돼야 한다
            subprocess.run(
                [ffmpeg, "-hide_banner", "-nostdin", "-y",
                 "-f", "lavfi", "-i", "color=c=black:s=320x568:r=30:d=3",
                 "-f", "lavfi", "-i", "sine=frequency=1000:sample_rate=48000:d=3",
                 "-af", "volume=0.9", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                 "-c:a", "aac", "-shortest", str(raw)],
                check=True, capture_output=True, text=True)
            final = tmp / "final.mp4"
            summary = adapter.export_normalized(str(raw), str(final))
            self.assertEqual(summary["verdict"], "PASS")
            self.assertLessEqual(
                abs(summary["final_measured"]["input_i"]
                    - adapter.LOUDNESS_TARGET_I),
                adapter.LOUDNESS_TOLERANCE)
            self.assertLessEqual(summary["final_measured"]["input_tp"],
                                 adapter.LOUDNESS_TARGET_TP)
            record = json.loads(
                (tmp / "final.mp4.loudness.json").read_text())
            self.assertEqual(record["final_sha256"], summary["final_sha256"])
            # raw를 덮어쓰거나 링크를 따라가는 export는 거부하고 원본을 지킨다
            with self.assertRaises(SystemExit):
                adapter.export_normalized(str(raw), str(raw))
            import os
            link = tmp / "link.mp4"
            os.symlink(final, link)
            with self.assertRaises(SystemExit):
                adapter.export_normalized(str(raw), str(link))

    def _make_raw(self, tmp, ffmpeg):
        import subprocess
        raw = tmp / "raw.mp4"
        subprocess.run(
            [ffmpeg, "-hide_banner", "-nostdin", "-y",
             "-f", "lavfi", "-i", "color=c=black:s=320x568:r=30:d=3",
             "-f", "lavfi", "-i", "sine=frequency=1000:sample_rate=48000:d=3",
             "-af", "volume=0.9", "-c:v", "libx264", "-pix_fmt", "yuv420p",
             "-c:a", "aac", "-shortest", str(raw)],
            check=True, capture_output=True, text=True)
        return raw

    def test_22_unrelated_existing_export_pair_sentinels_kept(self):
        import shutil
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            self.skipTest("ffmpeg 없음")
        with tempfile.TemporaryDirectory() as tmp:
            tmp = pathlib.Path(tmp)
            raw = self._make_raw(tmp, ffmpeg)
            # 무관한 기존 쌍: 둘 다 sentinel이면 어느 쪽도 덮어쓰지 않는다
            final = tmp / "final.mp4"
            sidecar = tmp / "final.mp4.loudness.json"
            final.write_text("SENTINEL-MP4")
            sidecar.write_text("SENTINEL-JSON")
            with self.assertRaises(SystemExit):
                adapter.export_normalized(str(raw), str(final))
            self.assertEqual(final.read_text(), "SENTINEL-MP4")
            self.assertEqual(sidecar.read_text(), "SENTINEL-JSON")
            # 하나만 있는 불완전한 쌍도 덮어쓰지 않는다
            sidecar.unlink()
            with self.assertRaises(SystemExit):
                adapter.export_normalized(str(raw), str(final))
            self.assertEqual(final.read_text(), "SENTINEL-MP4")
            final.unlink()
            sidecar.write_text("SENTINEL-JSON")
            with self.assertRaises(SystemExit):
                adapter.export_normalized(str(raw), str(final))
            self.assertEqual(sidecar.read_text(), "SENTINEL-JSON")
            self.assertFalse(final.exists())

    def test_23_owned_pair_reexport_and_sidecar_failure_rolls_back(self):
        import hashlib
        import shutil
        from unittest import mock
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            self.skipTest("ffmpeg 없음")
        with tempfile.TemporaryDirectory() as tmp:
            tmp = pathlib.Path(tmp)
            raw = self._make_raw(tmp, ffmpeg)
            raw_sha = hashlib.sha256(raw.read_bytes()).hexdigest()
            final = tmp / "final.mp4"
            sidecar = tmp / "final.mp4.loudness.json"
            summary = adapter.export_normalized(
                str(raw), str(final), manifest_revision="rev-test-1",
                expected_raw_sha256=raw_sha)
            self.assertEqual(summary["manifest_revision"], "rev-test-1")
            self.assertEqual(summary["raw_sha256"], raw_sha)
            prev_final = final.read_bytes()
            prev_sidecar = sidecar.read_text()
            # 소유권이 확인되는 자기 쌍은 재export로 교체할 수 있다
            summary2 = adapter.export_normalized(
                str(raw), str(final), manifest_revision="rev-test-2")
            self.assertEqual(summary2["manifest_revision"], "rev-test-2")
            prev_final = final.read_bytes()
            prev_sidecar = sidecar.read_text()
            # sidecar 설치만 실패하면 이전 export 쌍이 그대로 복원돼야 한다
            real_replace = adapter.os.replace
            def fail_sidecar(src, dst):
                if str(dst) == str(sidecar):
                    raise OSError("injected sidecar install failure")
                return real_replace(src, dst)
            with mock.patch.object(adapter.os, "replace",
                                   side_effect=fail_sidecar):
                with self.assertRaises(SystemExit):
                    adapter.export_normalized(
                        str(raw), str(final),
                        manifest_revision="rev-test-3")
            self.assertEqual(final.read_bytes(), prev_final)
            self.assertEqual(sidecar.read_text(), prev_sidecar)
            self.assertEqual(json.loads(prev_sidecar)["manifest_revision"],
                             "rev-test-2")
            # 기대 raw SHA가 다르면 설치 전에 중단한다
            with self.assertRaises(SystemExit):
                adapter.export_normalized(
                    str(raw), str(final), expected_raw_sha256="0" * 64)
            self.assertEqual(final.read_bytes(), prev_final)
            self.assertEqual(sidecar.read_text(), prev_sidecar)


if __name__ == "__main__":
    unittest.main()
