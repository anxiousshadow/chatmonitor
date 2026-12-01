from PIL import Image, ImageDraw

size = 256
img = Image.new("RGBA", (size, size), (0, 0, 0, 0))

# Outer dark purple border & main circle
base = Image.new("RGBA", (size, size), (0, 0, 0, 0))
d_base = ImageDraw.Draw(base)
d_base.ellipse([8, 8, size - 8, size - 8], fill="#380b61")
d_base.ellipse([16, 16, size - 16, size - 16], fill="#5e179e")

# Radial inner glow
glow = Image.new("RGBA", (size, size), (0, 0, 0, 0))
d_glow = ImageDraw.Draw(glow)
for r in range(104, 10, -2):
    t = 1 - (r / 104)
    red = int(94 + (155 - 94) * t)
    green = int(23 + (75 - 23) * t)
    blue = int(158 + (220 - 158) * t)
    d_glow.ellipse([128 - r, 128 - r, 128 + r, 128 + r], fill=(red, green, blue, 255))

# Glossy top highlight clipped to inner circle
gloss = Image.new("RGBA", (size, size), (0, 0, 0, 0))
d_gloss = ImageDraw.Draw(gloss)
d_gloss.ellipse([24, 18, size - 24, 155], fill=(255, 255, 255, 75))

mask = Image.new("L", (size, size), 0)
ImageDraw.Draw(mask).ellipse([18, 18, size - 18, size - 18], fill=255)

img = Image.alpha_composite(base, glow)
img.paste(Image.alpha_composite(img, gloss), (0, 0), mask)

# White magnifying glass
draw = ImageDraw.Draw(img)
draw.line([(146, 146), (186, 186)], fill="#ffffff", width=20)
draw.ellipse([176, 176, 196, 196], fill="#ffffff")
draw.ellipse([70, 70, 164, 164], outline="#ffffff", width=18)

img.save("app_icon.ico", format="ICO", sizes=[(256, 256), (128, 128), (64, 64), (32, 32), (16, 16)])
