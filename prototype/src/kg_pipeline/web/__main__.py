import argparse
from pathlib import Path

import uvicorn

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Lokální KG Explorer')
    parser.add_argument('--reload', action='store_true', help='Vývoj: znovu načíst backend při změně Python zdrojů.')
    args = parser.parse_args()
    uvicorn.run('kg_pipeline.web.app:create_app', factory=True, host='127.0.0.1', port=8000, workers=1,
                reload=args.reload, reload_dirs=[str(Path(__file__).resolve().parents[2])] if args.reload else None)
