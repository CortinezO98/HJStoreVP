"""Regresiones aisladas de decodificadores Pillow; no carga app ni .env.

Los tests de imagen requieren Pillow instalado. Las comprobaciones estáticas
funcionan aun sin esa dependencia, pero no sustituyen las regresiones reales.
"""
import ast
import io
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

try:
    from PIL import Image, ImageOps, UnidentifiedImageError, features
except ImportError:
    Image = ImageOps = UnidentifiedImageError = features = None

BACKEND = Path(__file__).resolve().parents[1]
ENDPOINT = BACKEND / "app/api/v1/endpoints/images.py"
ALLOWED = ("JPEG", "PNG", "WEBP", "GIF")


class HTTPException(Exception):
    def __init__(self, status_code, detail):
        self.status_code = status_code
        self.detail = detail


def normalizer():
    # Extraer literalmente la función de normalización del endpoint y sus
    # constantes de política; no importar routers, configuración ni DB.
    tree = ast.parse(ENDPOINT.read_text(encoding="utf-8-sig"))
    allowed_names = {"MAX_IMAGE_PIXELS", "FORMATS", "CATALOG_IMAGE_FORMATS"}
    statements = [
        node for node in tree.body
        if isinstance(node, ast.Assign) and len(node.targets) == 1
        and isinstance(node.targets[0], ast.Name) and node.targets[0].id in allowed_names
        or isinstance(node, ast.FunctionDef) and node.name == "normalize_image"
    ]
    assert len(statements) == 4
    namespace = {
        "Image": Image, "ImageOps": ImageOps, "UnidentifiedImageError": UnidentifiedImageError,
        "HTTPException": HTTPException, "io": io, "MAX_SIZE_BYTES": 5 * 1024 * 1024,
    }
    exec(compile(ast.Module(body=statements, type_ignores=[]), str(ENDPOINT), "exec"), namespace)
    return namespace


class TestImagePolicyStatic(unittest.TestCase):
    def test_decoder_allowlist_on_all_endpoint_open_calls(self):
        tree = ast.parse(ENDPOINT.read_text(encoding="utf-8-sig"))
        calls = [
            node for node in ast.walk(tree)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name) and node.func.value.id == "Image"
            and node.func.attr == "open"
        ]
        self.assertEqual(len(calls), 3)
        output = []
        for call in sorted(calls, key=lambda n: n.lineno):
            keyword = next((kw for kw in call.keywords if kw.arg == "formats"), None)
            self.assertIsNotNone(keyword, f"Image.open sin allowlist en linea {call.lineno}")
            output.append(ast.unparse(keyword.value))
        self.assertEqual(output, ["CATALOG_IMAGE_FORMATS", "CATALOG_IMAGE_FORMATS", "('WEBP',)"])

    def test_no_imagemath_use_in_runtime_python(self):
        # Vigilancia estática de imports/referencias directas a la superficie
        # afectada. No es un análisis exhaustivo de código dinámico.
        files = sorted((BACKEND / "app").rglob("*.py"))
        self.assertTrue(files)
        suspect = {"ImageMath", "_imagingmath", "PIL.ImageMath", "PIL._imagingmath"}
        found = []
        for path in files:
            tree = ast.parse(path.read_text(encoding="utf-8-sig"))
            for node in ast.walk(tree):
                values = []
                if isinstance(node, ast.Import):
                    values = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom):
                    values = [node.module or "", *(alias.name for alias in node.names)]
                elif isinstance(node, ast.Attribute):
                    values = [node.attr]
                elif isinstance(node, ast.Name):
                    values = [node.id]
                elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                    values = [node.value]
                if suspect.intersection(values):
                    found.append((path.relative_to(BACKEND).as_posix(), node.lineno))
        self.assertEqual(found, [], "Nueva referencia a la superficie ImageMath")


@unittest.skipUnless(Image is not None, "Pillow no instalado en este interprete")
class TestPillowDecoderSecurity(unittest.TestCase):
    def setUp(self):
        self.namespace = normalizer()
        self.normalize = self.namespace["normalize_image"]

    @staticmethod
    def pattern(mode="RGB"):
        image = Image.new(mode, (128, 128))
        for y in range(128):
            for x in range(128):
                rgb = ((x * 3 + y * 7) % 256, (x * 9 + y * 2) % 256, (x * 5 + y * 11) % 256)
                image.putpixel((x, y), rgb + ((x + y) % 256,) if mode == "RGBA" else rgb)
        return image

    def encoded(self, format_name, mode="RGB"):
        output = io.BytesIO()
        self.pattern(mode).save(output, format=format_name)
        return output.getvalue()

    def test_supported_input_formats_and_output_webp(self):
        self.assertTrue(features.check("webp"), "Pillow sin soporte WEBP")
        for format_name in ALLOWED:
            with self.subTest(format=format_name):
                content = self.encoded(format_name)
                with patch.object(Image, "open", wraps=Image.open) as spy:
                    normalized, extension = self.normalize(content)
                self.assertEqual(extension, "webp")
                self.assertEqual([c.kwargs.get("formats") for c in spy.call_args_list],
                                 [ALLOWED, ALLOWED, ("WEBP",)])
                with Image.open(io.BytesIO(normalized), formats=("WEBP",)) as decoded:
                    self.assertEqual(decoded.size, (128, 128))
                    self.assertEqual(decoded.format, "WEBP")
                    decoded.verify()

    def test_tiff_and_bmp_never_probe_disallowed_decoders(self):
        # Archivos benignos, no payloads de explotación.
        inputs = {name: self.encoded(name) for name in ("TIFF", "BMP")}
        Image.init()
        for name, content in inputs.items():
            with self.subTest(format=name):
                opener = Mock(side_effect=AssertionError("Decodificador ajeno al catálogo"))
                accept = Mock(side_effect=AssertionError("No debe identificar formatos ajenos"))
                with patch.dict(Image.OPEN, {name: (opener, accept)}):
                    with self.assertRaises(HTTPException) as error:
                        self.normalize(content)
                self.assertEqual(error.exception.status_code, 415)
                opener.assert_not_called()
                accept.assert_not_called()

    def test_invalid_content_returns_415(self):
        with self.assertRaises(HTTPException) as error:
            self.normalize(b"not an image")
        self.assertEqual(error.exception.status_code, 415)

    def test_byte_limit_precedes_decoder(self):
        self.namespace["MAX_SIZE_BYTES"] = 8
        with patch.object(Image, "open", side_effect=AssertionError("No debe decodificar")) as spy:
            with self.assertRaises(HTTPException) as error:
                self.normalize(b"x" * 9)
        self.assertEqual(error.exception.status_code, 413)
        spy.assert_not_called()

    def test_pixel_limit_precedes_second_open(self):
        content = self.encoded("PNG")
        self.namespace["MAX_IMAGE_PIXELS"] = 100
        with patch.object(Image, "open", wraps=Image.open) as spy:
            with self.assertRaises(HTTPException) as error:
                self.normalize(content)
        self.assertEqual(error.exception.status_code, 413)
        spy.assert_called_once()

    def test_alpha_survives_normalization(self):
        content = self.encoded("PNG", "RGBA")
        normalized, extension = self.normalize(content)
        self.assertEqual(extension, "webp")
        with Image.open(io.BytesIO(normalized), formats=("WEBP",)) as decoded:
            self.assertEqual(decoded.mode, "RGBA")
            low, high = decoded.getchannel("A").getextrema()
            self.assertLess(low, high)

    def test_uniform_image_still_rejected(self):
        buffer = io.BytesIO()
        Image.new("RGB", (128, 128), (100, 100, 100)).save(buffer, format="PNG")
        with self.assertRaises(HTTPException) as error:
            self.normalize(buffer.getvalue())
        self.assertEqual(error.exception.status_code, 422)


if __name__ == "__main__":
    unittest.main()
