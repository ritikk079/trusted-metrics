"""The AI analyst. The model picks a certified metric; the numbers always come from the engine."""
import json
from datetime import date, datetime, timedelta, timezone

from .db import ROOT
from .engine import Refused

MAX_TURNS = 8
LOG = ROOT / "logs" / "answers.jsonl"


def _tool(name, description, properties):
    return {"name": name, "description": description,
            "input_schema": {"type": "object", "properties": properties,
                             "required": list(properties), "additionalProperties": False}}


def tools(engine):
    dims = list(engine.dimensions)
    text = {"type": "string"}
    return [
        _tool("query_metric", "Get a certified metric for a date range (both dates included). "
              "Use an empty string for any filter or group_by you do not need.",
              {"metric": {"type": "string", "enum": list(engine.metrics)},
               "start_date": text, "end_date": text,
               **{d: text for d in dims},
               "group_by": {"type": "string", "enum": ["", *dims]}}),
        _tool("refuse", "Use when the certified metrics cannot answer the question exactly.",
              {"reason": text}),
    ]


def last_full_month(last):
    """First and last day of the latest month that is complete when the data ends on `last`."""
    end = date.fromisoformat(str(last))
    if (end + timedelta(days=1)).month == end.month:
        end = end.replace(day=1) - timedelta(days=1)
    return end.replace(day=1).isoformat(), end.isoformat()


def system_prompt(engine):
    metrics = "\n".join(f"- {n}: {m['description']}" for n, m in engine.metrics.items())
    dims = "\n".join(f"- {d}: {text} Values: {', '.join(map(str, engine.values(d)[:40]))}"
                     for d, text in engine.dimensions.items())
    return f"""You are a data analyst for a web shop. You answer only with the certified metrics below.
The data covers {engine.first} to {engine.last}. "Last month" means {" to ".join(last_full_month(engine.last))},
the last full month in the data, whatever today's date is.

Metrics:
{metrics}

Dimensions you can filter or group by:
{dims}

Call refuse if the question needs a metric, dimension or time range that is not listed, asks why
something happened, asks for a forecast, or is too vague to map to one definition. A close but
different metric is not an acceptable substitute. After the results arrive, answer in one or two
sentences and use only numbers returned by the tool."""


def ask(question, engine, client, log=True):
    messages = [{"role": "user", "content": question}]
    results, refusal, text = [], None, ""
    for _ in range(MAX_TURNS):
        response = client.create(system=system_prompt(engine), tools=tools(engine), messages=messages)
        if response.stop_reason == "refusal":
            refusal = "The model declined to answer."
            break
        messages.append({"role": "assistant", "content": response.content})
        calls = [b for b in response.content if b.type == "tool_use"]
        if not calls:
            text = " ".join(b.text for b in response.content if b.type == "text").strip()
            break
        replies = []
        for call in calls:
            reply = {"type": "tool_result", "tool_use_id": call.id}
            try:
                if call.name == "refuse":
                    refusal = call.input.get("reason") or "No reason given."
                    reply["content"] = "Refusal recorded."
                else:
                    args = call.input
                    result = engine.query(
                        args["metric"], args["start_date"], args["end_date"],
                        {d: args.get(d) for d in engine.dimensions}, args.get("group_by"))
                    results.append(result)
                    reply["content"] = json.dumps(result["rows"])
            except Refused as e:
                reply.update(content=str(e), is_error=True)
            except KeyError as e:
                reply.update(content=f"Missing argument: {e}", is_error=True)
            replies.append(reply)
        if refusal:
            break
        messages.append({"role": "user", "content": replies})

    if not refusal and not results:
        refusal = text or "No certified result was produced."
    answer = {
        "time": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "question": question,
        "data": engine.folder.name,
        "model": getattr(client, "model", "unknown"),
        "status": "refused" if refusal else "answered",
        "reason": refusal,
        "text": None if refusal else text,
        "results": [] if refusal else results,
    }
    if log:
        LOG.parent.mkdir(exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps(answer) + "\n")
    return answer


def show(answer):
    if answer["status"] == "refused":
        return f"I can't answer this reliably: {answer['reason']}"
    out = [answer["text"] or ""]
    for r in answer["results"]:
        out += ["", f"Metric: {r['metric']} - {r['definition']}",
                f"Period: {r['period'][0]} to {r['period'][1]}  Filters: {r['filters'] or 'none'}",
                f"SQL: {r['sql']}  {r['params']}"]
        out += [f"  {row}" for row in r["rows"][:15]]
    out.append(f"\nData: {answer['data']}" +
               (" (SYNTHETIC, not real shop figures)" if answer["data"] == "sample" else ""))
    return "\n".join(out)
