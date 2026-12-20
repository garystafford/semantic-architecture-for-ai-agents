"""Post-run investigation of Q03. No changes to the model scores."""

import sys
from cases import Path, read, write, Local, closing


def investigate(run, dst):
    r = read(run / "live/Q03-1-sparql.json")
    args = r["calls"][r["answer"]["evidence"] - 1]["args"]
    assert "e:groupMember ?parent" in args["text"]
    inverse = {
        **args,
        "text": args["text"].replace("e:groupMember ?parent", "e:memberOf ?parent"),
    }
    out = {"generated": args, "manual": inverse}
    for label, file in [
        ("original", "bank.json"),
        ("added", "diagnostics/Q03-gain.json"),
    ]:
        with closing(Local(run / file, "sparql")) as e:
            out[label] = dict(
                generated=e.execute(args, False), manual=e.execute(inverse, False)
            )
    assert (
        out["original"]["generated"]
        == out["original"]["manual"]
        == r["calls"][r["answer"]["evidence"] - 1]["result"]
    )
    assert out["added"]["generated"] == out["original"]["generated"]
    key = read(run / "diagnostics/keys.json")["Q03-gain"]
    assert out["added"]["manual"] == dict(ids=key["ids"], value=key["value"])
    assert not (dst / "example.json").exists()
    write(dst / "example.json", out)


if __name__ == "__main__":
    investigate(Path(sys.argv[1]), Path(sys.argv[2]))
