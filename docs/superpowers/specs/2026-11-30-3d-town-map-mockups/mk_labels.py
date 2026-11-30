import os
os.chdir(os.path.dirname(os.path.abspath(__file__)))
p = 'labels.template.html'; s = open(p, encoding='utf-8').read()
a = s.index('  // labels\n'); b = s.index('  // pointing, picking, placing')
js = open('labels.js', encoding='utf-8').read()
s = s[:a] + js + s[b:]
s = s.replace("    if (o.paint) paintLabels();\n", "")
s = s.replace("    const t = tileAt(e);\n    if (o.editor", "    const t = tileAt(e); hoverRoad = t;\n    if (o.editor")
s = s.replace("    for (const { el, p } of tags) { v3.copy(p).project(cam); el.style.left = ((v3.x + 1) / 2 * w) + 'px'; el.style.top = ((1 - v3.y) / 2 * h) + 'px'; }", "    drawLabels(w, h);")
if "demo('d-pick'" in s:
  a = s.index("demo('d-pick'"); b = s.index('</script></body>')
  s = s[:a] + """const base = { camera: 'free', upset: 'tint', hover: 'lift' };
demo('d-float', { ...base, labels: 'float' });
demo('d-leader', { ...base, labels: 'leader' });
demo('d-flag', { ...base, labels: 'flag' });
demo('d-quiet', { ...base, labels: 'quiet' });
""" + s[b:]
open(p, 'w', encoding='utf-8').write(s)
t = open('town2.json', encoding='utf-8').read()
open('.superpowers/brainstorm/1517-1796015424/content/labels.html', 'w', encoding='utf-8').write(s.replace('/*TOWN*/null', t))
print('ok', s.count('drawLabels'), 'tags' in s, 'paintLabels' in s)
