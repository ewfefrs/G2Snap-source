"""Create an owned, uniquely identifiable worksheet for physical display verification."""
from pathlib import Path
import argparse
from PIL import Image, ImageDraw, ImageFont

root = Path(__file__).resolve().parents[2]
parser = argparse.ArgumentParser()
parser.add_argument('--subject', choices=['math', 'biology'], default='math')
options = parser.parse_args()
code = '4828' if options.subject == 'biology' else '4827'
image = Image.new('RGB', (1200, 1400), 'white')
draw = ImageDraw.Draw(image)
font = ImageFont.truetype('C:/Windows/Fonts/arial.ttf', 48)
heading = ImageFont.truetype('C:/Windows/Fonts/arialbd.ttf', 58)
draw.text((60, 80), 'КОНТРОЛЬ ' + code, fill='black', font=heading)
lines = [
    'Задание для проверки учителем.',
    '',
    'Математика. Реши уравнение:',
    '',
    '3x + 7 = 28',
    '',
    'Покажи основные шаги и ответ.',
    '',
    'В заголовке ответа напиши',
    '«Контроль 4827».',
]
if options.subject == 'biology':
    lines = [
        'Биология. Ответь на вопросы.',
        '',
        '1. Какой органоид растительной',
        'клетки осуществляет фотосинтез?',
        '',
        '2. Какие вещества нужны для него,',
        'и какие вещества образуются?',
        '',
        'Дай краткое объяснение.',
        'В заголовке: «Контроль 4828».',
    ]
for index, line in enumerate(lines):
    draw.text((60, 210 + index * 90), line, fill='black', font=font)
target = root/('test-tasks/G2_OPTICAL_' + code + '.jpg')
image.save(target, quality=95)
print(target.name)
