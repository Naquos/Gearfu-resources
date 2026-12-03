import unittest

from PIL import Image

from scripts.render_monsters import components, render


class RenderMonstersTest(unittest.TestCase):
    def test_empty_nested_sprite_is_ignored(self):
        shapes = {1: (0, 0, 65535, 65535, 2, 2, 0, 0)}
        sprites = {
            2: (None, 3, ((), ()), ()),
            3: ("pose", 4, ((0, 0), (2, 2, 1), ()), (0, 0)),
        }
        parts = components((shapes, sprites, ((), (), ()), {}), 3, 0)
        self.assertEqual(len(parts), 1)
        self.assertEqual(parts[0][0], shapes[1])

    def test_group_applies_a_distinct_transform_to_each_child(self):
        shapes = {
            1: (0, 0, 32767, 65535, 2, 2, 0, 0),
            2: (32767, 0, 65535, 65535, 2, 2, 0, 0),
        }
        sprites = {3: ("pose", 3, ((1, 2), ()), (2, 0, 2, 2))}
        animation = (shapes, sprites, ((), (), (0, 0, 4, 0)), {})
        parts = components(animation, 3, 0)
        self.assertEqual(parts[0][1][0, 2], 0)
        self.assertEqual(parts[1][1][0, 2], 4)
        atlas = Image.new("RGBA", (4, 2), "red")
        for y in range(2):
            for x in range(2, 4):
                atlas.putpixel((x, y), (0, 0, 255, 255))
        image = render(animation, atlas, 3, 0, 120)
        self.assertEqual(image.getpixel((25, 60)), (255, 0, 0, 255))
        self.assertEqual(image.getpixel((95, 60)), (0, 0, 255, 255))

    def test_render_flips_atlas_region_and_preserves_transparency(self):
        atlas = Image.new("RGBA", (2, 2))
        atlas.putdata([(255, 0, 0, 255), (255, 0, 0, 255),
                       (0, 0, 255, 255), (0, 0, 255, 255)])
        shapes = {1: (0, 0, 65535, 65535, 2, 2, 0, 0)}
        sprites = {2: ("pose", 2, (1,), (0,))}
        result = render((shapes, sprites, ((), (), ()), {}), atlas, 2, 0, 100)
        self.assertEqual(result.size, (100, 100))
        self.assertEqual(result.getpixel((0, 0))[3], 0)
        self.assertGreater(result.getpixel((50, 25))[2], result.getpixel((50, 25))[0])
        self.assertGreater(result.getpixel((50, 75))[0], result.getpixel((50, 75))[2])

    def test_missing_import_is_reported(self):
        sprites = {2: ("pose", 2, (99,), (0,))}
        with self.assertRaisesRegex(ValueError, "Missing sprite 99"):
            components(({}, sprites, ((), (), ()), {99: "external"}), 2, 0)


if __name__ == "__main__":
    unittest.main()
