from pathlib import Path
import secrets

root = Path(__file__).resolve().parent
target = root / '.env'
if target.exists():
    print('Existing environment preserved.')
else:
    text = (root / '.env.example').read_text(encoding='utf-8')
    text = text.replace('change-me-generate-a-strong-secret', secrets.token_hex(32))
    text = text.replace('change-me-generate-a-strong-jwt-secret', secrets.token_hex(32))
    with target.open('x', encoding='utf-8') as f:
        f.write(text)
    print('Secure environment created successfully.')
