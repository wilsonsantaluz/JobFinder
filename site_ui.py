"""Small, dependency-free presentation primitives for the public site."""
from html import escape

# All SVG paths are static, never sourced from job postings.
ICONS = {
    "search": '<circle cx="11" cy="11" r="7"/><path d="m16 16 4 4"/>',
    "arrow": '<path d="M5 12h14m-6-6 6 6-6 6"/>',
    "filter": '<path d="M4 7h16M7 12h10m-7 5h4"/><circle cx="7" cy="7" r="2" fill="currentColor" stroke="none"/>',
    "check": '<path d="m5 12 4 4L19 6"/>',
    "pin": '<path d="M20 10c0 5-8 10-8 10S4 15 4 10a8 8 0 1 1 16 0Z"/><circle cx="12" cy="10" r="2.5"/>',
    "briefcase": '<rect x="3" y="7" width="18" height="14" rx="3"/><path d="M8 7V4h8v3M3 13h18"/>',
    "building": '<rect x="5" y="3" width="14" height="18" rx="2"/><path d="M9 7h1m4 0h1M9 11h1m4 0h1M9 15h1m4 0h1M10 21v-3h4v3"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    "external": '<path d="M13 5h6v6m0-6-9 9m7-1v6H5V7h6"/>',
    "user": '<circle cx="12" cy="8" r="4"/><path d="M4 21v-3a8 8 0 0 1 16 0v3"/>',
}

def icon(name):
    return ('<svg class="icon" width="20" height="20" viewBox="0 0 24 24" fill="none" '
            'stroke="currentColor" stroke-width="1.7" stroke-linecap="round" '
            'stroke-linejoin="round" aria-hidden="true" focusable="false">' + ICONS[name] + '</svg>')

def company_mark(name):
    words = [w for w in str(name).split() if w and w[0].isalnum()]
    initials = "".join(w[0] for w in words[:2]).upper() or "J"
    hue = sum(ord(c) for c in str(name)) % 5
    return f'<span class="company-mark mark-{hue}" aria-hidden="true">{escape(initials)}</span>'

def metric(symbol, value, label):
    return (f'<div class="metric">{icon(symbol)}<div><strong>{escape(str(value))}</strong>'
            f'<span>{escape(label)}</span></div></div>')
