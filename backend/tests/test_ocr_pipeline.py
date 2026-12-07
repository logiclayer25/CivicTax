import numpy as np
from app.main import recognize_image_regions


class BatchedOCR:
    def ocr(self, image, det=True, rec=False, cls=False):
        if det:
            return [[
                [[5, 5], [55, 5], [55, 25], [5, 25]],
                [[65, 5], [115, 5], [115, 25], [65, 25]],
                [[125, 5], [175, 5], [175, 25], [125, 25]],
            ]]
        # PaddleOCR returns a single page wrapper containing every crop result.
        return [[("Application", .91), ("1600372077", .95), ("Receipt", .93)]]


def test_crop_batch_preserves_every_recognized_text_region_and_box():
    image = np.full((40, 190, 3), 255, dtype=np.uint8)
    lines = recognize_image_regions(BatchedOCR(), image)
    assert [text for text, _, _ in lines] == ["Application", "1600372077", "Receipt"]
    assert len(lines) == 3
    assert all(0 < confidence <= 1 and len(box) == 4 for _, confidence, box in lines)
