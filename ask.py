"""Ask a question:  python ask.py "What was the conversion rate in December 2020?"
Or query one metric without AI:  python ask.py --metric conversion_rate 2020-12-01 2020-12-31
"""
import sys

from trusted import analyst, gemini
from trusted.engine import Engine, Refused


def main(argv):
    if not argv:
        print(__doc__)
        return
    engine = Engine()
    if argv[0] == "--metric":
        try:
            result = engine.query(*argv[1:4])
        except Refused as e:
            print(f"I can't answer this reliably: {e}")
            return
        print(analyst.show({"status": "answered", "text": "", "results": [result],
                            "data": engine.folder.name}))
        return
    try:
        print(analyst.show(analyst.ask(" ".join(argv), engine, gemini.Client())))
    except gemini.GeminiError as e:
        print(e)


if __name__ == "__main__":
    main(sys.argv[1:])
