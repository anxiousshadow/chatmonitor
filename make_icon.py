from PIL import Image, ImageDraw

size = 256
img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
draw = ImageDraw.Draw(img)

# Rounded Twitch purple background
draw.rounded_rectangle([12, 12, size - 12, size - 12], radius=56, fill="#9147ff")

# Radar rings & eye center
draw.ellipse([48, 48, size - 48, size - 48], outline="#ffffff", width=12)
draw.ellipse([88, 88, size - 88, size - 88], outline="#00f593", width=10)
draw.ellipse([114, 114, size - 114, size - 114], fill="#ffffff")

img.save("app_icon.ico", format="ICO", sizes=[(256, 256), (128, 128), (64, 64), (32, 32), (16, 16)])
