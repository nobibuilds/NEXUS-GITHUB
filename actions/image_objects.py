"""Local person detection in a user-selected still image."""
from pathlib import Path
from core import outcome


def detect(parameters):
    path = Path(parameters["path"]).expanduser()
    return detect_image(path, path.name)


def detect_image(source, name):
    """Accept a file path or in-memory image stream from NEXUS Vision."""
    import cv2
    import numpy as np
    from PIL import Image, ImageOps
    with Image.open(source) as image:
        if image.width * image.height > 32000000:
            return outcome.failed("image_objects", "image exceeds 32 megapixels")
        image.thumbnail((1024, 1024))
        frame = cv2.cvtColor(np.array(ImageOps.exif_transpose(image).convert("RGB")), cv2.COLOR_RGB2BGR)
    boxes = []
    if frame.shape[0] >= 128 and frame.shape[1] >= 64:
        detector = cv2.HOGDescriptor()
        detector.setSVMDetector(cv2.HOGDescriptor_getDefaultPeopleDetector())
        boxes, _ = detector.detectMultiScale(frame)
    return f"Person detector found {len(boxes)} candidate(s) in {name}. Boxes in {frame.shape[1]}x{frame.shape[0]} preview coordinates: {list(map(tuple, boxes))}"


TOOL = {"name": "image_objects", "description": "Analyze an existing image locally for upright people using OpenCV. Reports candidate rectangles.",
        "parameters": {"type": "OBJECT", "properties": {"path": {"type": "STRING"}}, "required": ["path"]}, "handler": detect}
