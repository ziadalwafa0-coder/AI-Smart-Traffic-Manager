"""Integration test running the real YOLO + ByteTrack pipeline on the bundled demo video."""

from pathlib import Path
import tempfile

from core.video_processor import VideoTrafficProcessor, validate_video_source


def test_real_traffic_video_end_to_end_pipeline():
    demo_path = Path("assets/demo_traffic.mp4")
    assert demo_path.exists(), "Bundled demo video assets/demo_traffic.mp4 must exist"

    ok, msg, info = validate_video_source(str(demo_path))
    assert ok is True, msg
    assert info is not None and info["width"] == 960 and info["height"] == 540

    processor = VideoTrafficProcessor(settings_path="config/settings.yaml", roi_path="config/roi.json")
    with tempfile.TemporaryDirectory() as tmpdir:
        csv_out = Path(tmpdir) / "cv_telemetry.csv"
        telemetry = processor.run_batch(demo_path, max_frames=90, output_csv=csv_out)

        assert processor.detector.loaded_model_name is not None
        assert telemetry["data_source"] == "COMPUTER_VISION"
        assert telemetry["frame_idx"] == 90
        assert telemetry["counting"] is not None
        assert telemetry["counting"]["total_unique_vehicles"] >= 3
        assert "total_crossed" in telemetry["counting"]
        assert telemetry["congestion"] is not None
        assert telemetry["congestion"]["is_estimated"] is True
        assert telemetry["congestion"]["estimation_basis"] == "image_space_uncalibrated"
        assert telemetry["performance"]["detection_fps"] > 0.0
        assert telemetry["performance"]["tracking_fps"] > 0.0
        assert telemetry["performance"]["processing_latency_ms"] > 0.0
        assert telemetry["signal"] is not None
        assert telemetry["signal"]["state_version"] >= 90
        assert len(telemetry["signal"]["decision_log"]) >= 1
        assert len(telemetry["history"]) >= 5
        assert csv_out.exists()
