"""Comprehensive unit & integration test suite for the Art Automation Engine."""

from __future__ import annotations

import csv
import json
import os
import shutil
import socket
import sys
import tempfile
import threading
import unittest
import zipfile
from datetime import datetime
from pathlib import Path
from unittest import mock

import numpy as np
from PIL import Image, ImageDraw

ENGINE_ROOT = Path(__file__).resolve().parent.parent
if str(ENGINE_ROOT) not in sys.path:
    sys.path.insert(0, str(ENGINE_ROOT))

import pipeline
from adapters import adobe_stock, creative_fabrica, design_bundles, freepik
from modules import (
    file_packager,
    gemini_client,
    image_generator,
    mockup_compositor,
    prompt_synthesizer,
    seo_copywriter,
    trend_research,
    upscaler,
    vision_qc,
)


def _create_rich_test_artwork(dest_path: Path, width: int = 1024, height: int = 1280) -> Path:
    """Create a realistic textured multi-tone image (high Laplacian detail + contrast) for offline tests."""
    rng = np.random.default_rng(123)
    y = np.linspace(0.0, 1.0, height, dtype=np.float32)[:, None]
    x = np.linspace(0.0, 1.0, width, dtype=np.float32)[None, :]

    r = np.clip(90 + 110 * np.sin(y * 3.1) + 35 * np.cos(x * 7.0), 0, 255)
    g = np.clip(110 + 85 * np.cos(y * 4.5 + x * 2.0) + 30 * np.sin(x * 9.0), 0, 255)
    b = np.clip(75 + 95 * (1.0 - y) + 40 * np.sin((x + y) * 11.0), 0, 255)

    canvas = np.stack([r, g, b], axis=-1).astype(np.float32)
    brush_noise = rng.normal(0.0, 14.0, size=(height, width, 3)).astype(np.float32)
    canvas = np.clip(canvas + brush_noise, 0, 255).astype(np.uint8)

    pil = Image.fromarray(canvas, mode="RGB")
    draw = ImageDraw.Draw(pil)
    draw.ellipse([220, 260, 780, 820], fill=(212, 168, 92), outline=(64, 48, 32), width=6)
    draw.rectangle([120, 860, 900, 1180], fill=(74, 96, 68), outline=(42, 54, 38), width=4)

    dest_path.parent.mkdir(parents=True, exist_ok=True)
    pil.save(dest_path, "JPEG", quality=95)
    pil.close()
    return dest_path


class ArtEngineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = Path(tempfile.mkdtemp(prefix="art_engine_test_"))
        self.config = pipeline.load_config()

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_01_credential_placeholders(self) -> None:
        self.assertFalse(gemini_client.is_real_credential(""))
        self.assertFalse(gemini_client.is_real_credential("your_gemini_api_key_here"))
        self.assertFalse(gemini_client.is_real_credential("your_adobe_sftp_username"))
        self.assertTrue(gemini_client.is_real_credential("AIzaSyRealKey1234567890"))

        with mock.patch.dict(
            os.environ,
            {
                "GEMINI_API_KEY": "your_gemini_api_key_here",
                "ADOBE_SFTP_USER": "your_adobe_sftp_username",
                "ADOBE_SFTP_PASS": "your_adobe_sftp_password",
                "FREEPIK_FTP_USER": "your_freepik_ftp_username",
                "FREEPIK_FTP_PASS": "your_freepik_ftp_password",
                "PAYONEER_ACCOUNT_EMAIL": "your_payoneer_email@example.com",
            },
            clear=False,
        ):
            status = pipeline.check_credentials_status()
            self.assertFalse(status["gemini_api_key"])
            self.assertFalse(status["adobe_stock_sftp"])
            self.assertFalse(status["freepik_ftp"])
            self.assertFalse(status["payoneer_email"])

    def test_02_trend_research_and_rotation(self) -> None:
        history_path = self.tmp_dir / "niche_history.json"
        now = datetime(2026, 12, 10, 9, 0, 0)

        with mock.patch.dict(
            os.environ,
            {"GEMINI_API_KEY": "", "DAHL_API_KEY": "", "REPLICATE_API_TOKEN": ""},
            clear=False,
        ):
            first = trend_research.get_trending_niches(
                self.config, count=3, history_path=history_path, now=now, record_usage=True
            )
            self.assertEqual(len(first), 3)
            for item in first:
                self.assertIn("niche", item)
                self.assertIn("style", item)
                self.assertEqual(item["season"], "winter")

            second = trend_research.get_trending_niches(
                self.config, count=3, history_path=history_path, now=now, record_usage=True
            )
        first_names = {i["niche"] for i in first}
        second_names = {i["niche"] for i in second}
        self.assertTrue(first_names.isdisjoint(second_names), "7-day rotation should exclude recently used niches")

    def test_03_prompt_synthesizer_safety(self) -> None:
        niche = {"niche": "Misty Countryside", "style": "antique oil painting", "orientation": "portrait"}
        with mock.patch.dict(
            os.environ,
            {"GEMINI_API_KEY": "", "DAHL_API_KEY": "", "REPLICATE_API_TOKEN": ""},
            clear=False,
        ):
            prompt_dict = prompt_synthesizer.build_prompt(niche, raw_dir=self.tmp_dir, sequence_override=7)
        self.assertTrue(prompt_dict["job_id"].endswith("_misty_countryside_007"))
        self.assertIn("Disney", prompt_dict["negative_prompt"])
        self.assertIn("Banksy", prompt_dict["negative_prompt"])
        sanitized = prompt_synthesizer._sanitize_prompt_text("landscape in Disney and Banksy style")
        self.assertNotIn("Disney", sanitized)
        self.assertNotIn("Banksy", sanitized)

    def test_04_image_generator_validation_and_retry(self) -> None:
        bad_dest = self.tmp_dir / "bad.jpg"
        with self.assertRaises(ValueError):
            image_generator._save_and_verify_jpeg(b"tiny", bad_dest)

        sample_jpg = _create_rich_test_artwork(self.tmp_dir / "sample_src.jpg", 640, 800)
        sample_bytes = sample_jpg.read_bytes()

        prompt_dict = {"job_id": "20261127_test_001", "positive_prompt": "misty valley oil painting", "orientation": "portrait"}
        with (
            mock.patch.dict(os.environ, {"REPLICATE_API_TOKEN": ""}, clear=False),
            mock.patch("modules.image_generator._call_pollinations") as m_poll,
            mock.patch("time.sleep"),
        ):
            m_poll.side_effect = [
                (b'{"error":"busy"}', 503, {"Content-Type": "application/json", "Retry-After": "1"}),
                (sample_bytes, 200, {"Content-Type": "image/jpeg"}),
            ]
            out_path = image_generator.generate_image(prompt_dict, output_dir=self.tmp_dir, config=self.config)
            self.assertTrue(Path(out_path).exists())
            self.assertEqual(m_poll.call_count, 2)
            with Image.open(out_path) as trimmed_im:
                self.assertEqual(trimmed_im.size, (640, 740))

    def test_05_vision_qc_rubric(self) -> None:
        good_img = _create_rich_test_artwork(self.tmp_dir / "good.jpg")
        blank_img = self.tmp_dir / "blank.jpg"
        Image.new("RGB", (800, 1000), color=(200, 200, 200)).save(blank_img, "JPEG")

        with mock.patch.dict(
            os.environ,
            {"GEMINI_API_KEY": "your_gemini_api_key_here", "REPLICATE_API_TOKEN": ""},
            clear=False,
        ):
            good_res = vision_qc.check_image(good_img, {"niche": "Misty Countryside", "style": "oil"})
            bad_res = vision_qc.check_image(blank_img, {"niche": "Misty Countryside", "style": "oil"})

        self.assertTrue(good_res["pass"], f"Expected good image to pass, got {good_res}")
        self.assertGreaterEqual(good_res["score"], 7)
        self.assertFalse(bad_res["pass"], f"Expected blank image to fail, got {bad_res}")
        self.assertLess(bad_res["score"], 7)

    def test_06_to_09_upscale_mockup_seo_package_and_staging(self) -> None:
        job_id = "20261127_misty_countryside_001"
        raw_img = _create_rich_test_artwork(self.tmp_dir / "raw" / f"{job_id}.jpg", 1024, 1280)

        # Module 5: Upscaler + 5 ratios @ 300 DPI (force offline CPU path for unit test)
        with mock.patch.dict(os.environ, {"REPLICATE_API_TOKEN": ""}, clear=False):
            up_dir = upscaler.process(
                raw_img, job_id=job_id, orientation="portrait", output_root=self.tmp_dir / "upscaled", config=self.config
            )
        for ratio_key, expected_size in upscaler.PRINT_RATIOS.items():
            f = up_dir / f"{job_id}_{ratio_key}.jpg"
            self.assertTrue(f.exists(), f"Missing ratio file: {f}")
            with Image.open(f) as im:
                self.assertEqual(im.size, expected_size)
                dpi = im.info.get("dpi")
                self.assertIsNotNone(dpi)
                self.assertEqual(round(dpi[0]), 300)

        # Module 6: Mockup compositor
        mk_dir = mockup_compositor.create_mockups(up_dir, job_id=job_id, count=3, output_root=self.tmp_dir / "mockups")
        mockups = sorted(mk_dir.glob("mockup_*.jpg"))
        self.assertEqual(len(mockups), 3)
        with Image.open(mockups[0]) as mk_img:
            self.assertEqual(mk_img.size, (1800, 1400))

        # Module 7: SEO & IPTC/XMP Metadata + CSV + Listing Details
        prompt_dict = {"job_id": job_id, "niche": "Misty Countryside", "style": "antique oil painting"}
        with mock.patch.dict(
            os.environ,
            {"GEMINI_API_KEY": "your_gemini_api_key_here", "DAHL_API_KEY": "", "REPLICATE_API_TOKEN": ""},
            clear=False,
        ):
            metadata = seo_copywriter.generate_metadata(prompt_dict, config=self.config)

        self.assertLessEqual(len(metadata["title"]), 140)
        self.assertFalse(metadata["title"].isupper())
        self.assertEqual(len(metadata["keywords"]), 50)

        # Module 8: File packager
        pkgs = file_packager.package_all(up_dir, mk_dir, metadata, job_id, packages_root=self.tmp_dir / "packages")
        adobe_jpg = Path(pkgs["adobe"]["jpeg"])
        freepik_csv = Path(pkgs["freepik"]["csv"])
        cf_zip = Path(pkgs["creative_fabrica"]["zip"])

        self.assertTrue(adobe_jpg.exists())
        raw_jpeg_bytes = adobe_jpg.read_bytes()
        self.assertIn(b"Photoshop 3.0", raw_jpeg_bytes, "IPTC APP13 block missing from Adobe JPEG")
        self.assertIn(b"http://ns.adobe.com/xap/1.0/", raw_jpeg_bytes, "XMP APP1 block missing from Adobe JPEG")

        with open(freepik_csv, "r", encoding="utf-8") as fh:
            rows = list(csv.reader(fh))
        self.assertEqual(rows[0], ["Filename", "Title", "Keywords"])
        self.assertEqual(rows[1][0], f"{job_id}.jpg")
        self.assertEqual(len(rows[1][2].split(",")), 50)

        with zipfile.ZipFile(cf_zip, "r") as zf:
            names = set(zf.namelist())
            self.assertIn("Print_Size_and_Care_Guide.pdf", names)
            for ratio_key in upscaler.PRINT_RATIOS:
                self.assertIn(f"{job_id}_{ratio_key}.jpg", names)

        # Adapters C & D
        cf_res = creative_fabrica.prepare_creative_fabrica_package(job_id, package_info=pkgs["creative_fabrica"])
        db_res = design_bundles.prepare_design_bundles_package(job_id, package_info=pkgs["design_bundles"])
        self.assertEqual(cf_res["status"], "ready_for_manual_upload")
        self.assertEqual(db_res["status"], "ready_for_manual_upload")

    def test_10_adobe_sftp_and_freepik_ftp_adapters(self) -> None:
        adobe_jpg = _create_rich_test_artwork(self.tmp_dir / "adobe_upload.jpg", 600, 900)
        freepik_jpg = _create_rich_test_artwork(self.tmp_dir / "freepik_upload.jpg", 600, 750)
        freepik_csv = self.tmp_dir / "freepik_upload.csv"
        freepik_csv.write_text("Filename,Title,Keywords\nfreepik_upload.jpg,Test,art\n", encoding="utf-8")

        # 1. Placeholder credentials -> safe skip
        with mock.patch.dict(
            os.environ,
            {
                "ADOBE_SFTP_USER": "your_adobe_sftp_username",
                "ADOBE_SFTP_PASS": "your_adobe_sftp_password",
                "FREEPIK_FTP_USER": "your_freepik_ftp_username",
                "FREEPIK_FTP_PASS": "your_freepik_ftp_password",
            },
            clear=False,
        ):
            r_adobe = adobe_stock.upload({"jpeg": str(adobe_jpg)})
            r_fp = freepik.upload({"jpeg": str(freepik_jpg), "csv": str(freepik_csv)})
            self.assertEqual(r_adobe["status"], "skipped_unconfigured")
            self.assertEqual(r_fp["status"], "skipped_unconfigured")

        # 2. Mocked SFTP protocol verification for Adobe Stock
        mock_transport = mock.MagicMock()
        mock_sftp = mock.MagicMock()
        mock_sftp.stat.return_value = mock.MagicMock(st_size=adobe_jpg.stat().st_size)

        with (
            mock.patch.dict(
                os.environ,
                {"ADOBE_SFTP_HOST": "sftp.contributor.adobestock.com", "ADOBE_SFTP_USER": "realuser", "ADOBE_SFTP_PASS": "realpass123"},
                clear=False,
            ),
            mock.patch("paramiko.Transport", return_value=mock_transport),
            mock.patch("paramiko.SFTPClient.from_transport", return_value=mock_sftp),
        ):
            res = adobe_stock.upload({"jpeg": str(adobe_jpg)})
            self.assertEqual(res["status"], "uploaded")
            mock_sftp.put.assert_called_once_with(str(adobe_jpg), "adobe_upload.jpg")

        # 3. Mocked FTP (port 21) and SFTP (port 60022) verification for Freepik
        mock_ftp = mock.MagicMock()
        with (
            mock.patch.dict(
                os.environ,
                {"FREEPIK_FTP_HOST": "ftp.freepik.com", "FREEPIK_FTP_PORT": "21", "FREEPIK_FTP_USER": "realuser", "FREEPIK_FTP_PASS": "realpass123"},
                clear=False,
            ),
            mock.patch("adapters.freepik.FTP", return_value=mock_ftp),
        ):
            res_fp = freepik.upload({"jpeg": str(freepik_jpg), "csv": str(freepik_csv)})
            self.assertEqual(res_fp["status"], "uploaded")
            self.assertEqual(mock_ftp.storbinary.call_count, 2)

        mock_sftp.put.reset_mock()
        with (
            mock.patch.dict(
                os.environ,
                {"FREEPIK_FTP_HOST": "uploads.magnific.com", "FREEPIK_FTP_PORT": "60022", "FREEPIK_FTP_USER": "realuser", "FREEPIK_FTP_PASS": "realpass123"},
                clear=False,
            ),
            mock.patch("paramiko.Transport", return_value=mock_transport),
            mock.patch("paramiko.SFTPClient.from_transport", return_value=mock_sftp),
        ):
            res_sftp = freepik.upload({"jpeg": str(freepik_jpg), "csv": str(freepik_csv)})
            self.assertEqual(res_sftp["status"], "uploaded")
            self.assertEqual(res_sftp["protocol"], "sftp")
            self.assertEqual(mock_sftp.put.call_count, 2)

    def test_11_hybrid_dahl_and_replicate_routing(self) -> None:
        sample_jpg = _create_rich_test_artwork(self.tmp_dir / "flux.jpg", 896, 1120)
        sample_bytes = sample_jpg.read_bytes()

        with (
            mock.patch.dict(
                os.environ,
                {
                    "GEMINI_API_KEY": "your_gemini_api_key_here",
                    "DAHL_API_KEY": "dahl_real_test_key",
                    "REPLICATE_API_TOKEN": "r8_real_test_token",
                },
                clear=False,
            ),
            mock.patch("modules.gemini_client._call_dahl_text", return_value='{"title":"Warm Valley"}') as m_dahl,
            mock.patch("modules.replicate_client.generate_flux_image", return_value=sample_bytes) as m_flux,
            mock.patch(
                "modules.replicate_client.run_vision_json",
                return_value={"score": 9, "pass": True, "feedback": "Crisp", "provider_model": "google/gemini-2.5-flash"},
            ) as m_vis,
        ):
            text_out = gemini_client.generate_text("Return JSON")
            self.assertEqual(text_out, '{"title":"Warm Valley"}')
            m_dahl.assert_called_once()

            prompt_dict = {"job_id": "20261127_hybrid_001", "positive_prompt": "valley oil art", "orientation": "portrait", "niche": "Misty Countryside", "style": "oil"}
            img_path = image_generator.generate_image(prompt_dict, output_dir=self.tmp_dir, config=self.config)
            m_flux.assert_called_once()
            with Image.open(img_path) as im:
                self.assertEqual(im.size, (896, 1120))  # No bottom trim applied to Replicate images

            qc = vision_qc.check_image(img_path, prompt_dict)
            m_vis.assert_called_once()
            self.assertEqual(qc["source"], "vision_ai:google/gemini-2.5-flash")
            self.assertEqual(qc["score"], 9)


if __name__ == "__main__":
    unittest.main(verbosity=2)
