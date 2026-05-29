"""
HIK AI — Object Detection (YOLOv8n)

Lightweight object detection using YOLOv8 nano model.
Lazy-loaded — only loaded when a vision task explicitly needs it.

Requires: ultralytics, opencv-python-headless

NOTE: YOLOv8n uses ~50MB RAM. Suitable for the 8GB M1,
      but should still be unloaded after use.
"""

import asyncio
import structlog
from pathlib import Path
from typing import Optional

logger = structlog.get_logger(__name__)

# Lazy-loaded model
_yolo_model = None


def _get_model():
    """Lazy-load YOLOv8n."""
    global _yolo_model
    if _yolo_model is None:
        try:
            from ultralytics import YOLO
            _yolo_model = YOLO("yolov8n.pt")  # Auto-downloads ~6MB model
            logger.info("object_detection.model_loaded", model="yolov8n")
        except ImportError:
            logger.warning(
                "object_detection.ultralytics_not_installed",
                hint="Run: pip install ultralytics opencv-python-headless",
            )
            return None
    return _yolo_model


def unload_model() -> None:
    """Unload the YOLO model to free RAM."""
    global _yolo_model
    if _yolo_model is not None:
        del _yolo_model
        _yolo_model = None
        logger.info("object_detection.model_unloaded")


class ObjectDetector:
    """
    Detects objects in images using YOLOv8 nano.

    Usage:
        detector = ObjectDetector()
        objects = await detector.detect("/path/to/image.png")
    """

    async def is_available(self) -> bool:
        """Check if YOLO dependencies are installed."""
        try:
            from ultralytics import YOLO  # noqa: F401
            return True
        except ImportError:
            return False

    async def detect(self, image_path: str, confidence: float = 0.25) -> list[dict]:
        """
        Detect objects in an image.

        Args:
            image_path: Path to the image.
            confidence: Minimum confidence threshold.

        Returns:
            List of dicts with 'label', 'confidence', 'bbox'.
        """
        if not await self.is_available():
            logger.warning("object_detection.not_available")
            return [{"error": "Install: pip install ultralytics opencv-python-headless"}]

        model = await asyncio.to_thread(_get_model)
        if model is None:
            return [{"error": "Model failed to load"}]

        try:
            def _detect():
                results = model(image_path, conf=confidence, verbose=False)
                detections = []

                for result in results:
                    boxes = result.boxes
                    if boxes is not None:
                        for i in range(len(boxes)):
                            cls_id = int(boxes.cls[i])
                            label = result.names[cls_id]
                            conf = float(boxes.conf[i])
                            bbox = boxes.xyxy[i].tolist()

                            detections.append({
                                "label": label,
                                "confidence": round(conf, 3),
                                "bbox": [round(v, 1) for v in bbox],
                            })

                return detections

            detections = await asyncio.to_thread(_detect)
            logger.info(
                "object_detection.complete",
                image=Path(image_path).name,
                objects=len(detections),
            )
            return detections

        except Exception as e:
            logger.error("object_detection.error", error=str(e))
            return [{"error": str(e)}]

    async def detect_and_describe(self, image_path: str) -> str:
        """
        Detect objects and return a human-readable description.
        Suitable for voice output.
        """
        detections = await self.detect(image_path)

        if not detections:
            return "I don't see any recognizable objects."

        if "error" in detections[0]:
            return detections[0]["error"]

        # Group by label
        label_counts: dict[str, int] = {}
        for d in detections:
            label = d["label"]
            label_counts[label] = label_counts.get(label, 0) + 1

        descriptions = []
        for label, count in sorted(label_counts.items(), key=lambda x: -x[1]):
            if count > 1:
                descriptions.append(f"{count} {label}s")
            else:
                descriptions.append(f"a {label}")

        if len(descriptions) <= 3:
            return "I see " + ", ".join(descriptions) + "."
        else:
            top = descriptions[:3]
            return f"I see {', '.join(top)}, and {len(descriptions) - 3} more objects."
