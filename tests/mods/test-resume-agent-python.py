#!/usr/bin/env python3
"""Exercises the real PYTHON_CLONE_SCRIPT and PYTHON_SCAN_META_SCRIPT exported by hooks/mods/resume-agent.ts."""

import json
import os
import subprocess
import sys
import tempfile


def load_scripts(repo_root: str) -> tuple[str, str]:
    mod_path = os.path.join(repo_root, "hooks", "mods", "resume-agent.ts")
    expr = (
        f"import {{ PYTHON_CLONE_SCRIPT, PYTHON_SCAN_META_SCRIPT }} from {json.dumps(mod_path)};"
        "console.log(JSON.stringify({ clone: PYTHON_CLONE_SCRIPT, scan: PYTHON_SCAN_META_SCRIPT }));"
    )
    proc = subprocess.run(["bun", "-e", expr], capture_output=True, text=True, check=True)
    data = json.loads(proc.stdout)
    return data["clone"], data["scan"]


def main() -> None:
    repo_root = sys.argv[1] if len(sys.argv) > 1 else os.getcwd()
    clone_script, scan_script = load_scripts(repo_root)

    with tempfile.TemporaryDirectory(prefix="resume-agent-py-") as tmp:
        old_id = "a1111111111111111"
        new_id = "a2222222222222222"
        src = os.path.join(tmp, f"agent-{old_id}.jsonl")
        dst = os.path.join(tmp, f"agent-{new_id}.jsonl")

        # 1) Lone surrogate escape (\ud83d) + escaped \"agentId\":\"<old>\" inside string + nested toolUseResult.agentId + spaced agentId + partial tool_result + >128 trailing agent_progress rows containing nested "type":"user"/"assistant".
        raw_lines = [
            f'{{"type":"user","agentId":"{old_id}","uuid":"u1","sessionId":"s1","cwd":"/repo","message":{{"role":"user","content":"emoji \\ud83d and literal \\"agentId\\":\\"{old_id}\\""}},"toolUseResult":{{"agentId":"{old_id}"}}}}',
            f'{{"type": "assistant", "agentId": "{old_id}", "uuid": "a1", "sessionId": "s1", "cwd": "/repo", "message": {{"role": "assistant", "content": [{{"type": "tool_use", "id": "toolu_a", "name": "Bash", "input": {{}}}}, {{"type": "tool_use", "id": "toolu_b", "name": "Bash", "input": {{}}}}]}}}}',
            f'{{"type":"user","agentId":"{old_id}","uuid":"u2","sessionId":"s1","cwd":"/repo","message":{{"role":"user","content":[{{"type":"tool_result","tool_use_id":"toolu_a","content":"ok"}}]}}}}',
        ]
        for i in range(200):
            nested_role = "user" if i % 2 == 0 else "assistant"
            raw_lines.append(
                f'{{"parentUuid":"u2","isSidechain":true,"agentId":"{old_id}","type":"progress","uuid":"p{i}","data":{{"type":"agent_progress","message":{{"type":"{nested_role}","message":{{"role":"{nested_role}","content":"tick {i}"}}}}}}}}'
            )
        with open(src, "w", encoding="utf-8") as f:
            f.write("\n".join(raw_lines))

        res = subprocess.run([sys.executable, "-c", clone_script, src, dst, old_id, new_id], capture_output=True, text=True)
        assert res.returncode == 0, f"clone failed: {res.stderr}"

        with open(dst, "r", encoding="utf-8") as f:
            cloned_text = f.read()

        assert "\\ud83d" in cloned_text, "lone surrogate escape must be preserved verbatim"
        rows = [json.loads(line) for line in cloned_text.strip().splitlines()]
        assert len(rows) == 204, f"expected 204 rows (3 + 200 progress + 1 synthetic tool_result), got {len(rows)}"
        assert all(r["agentId"] == new_id for r in rows), "every row's top-level agentId must be rewritten"
        assert f'"agentId":"{old_id}"' in rows[0]["message"]["content"], "escaped agentId inside string content must stay untouched"
        assert rows[0]["toolUseResult"]["agentId"] == old_id, "nested toolUseResult.agentId must stay untouched"
        syn_blocks = rows[-1]["message"]["content"]
        assert len(syn_blocks) == 1 and syn_blocks[0]["tool_use_id"] == "toolu_b" and syn_blocks[0]["is_error"] is True

        # 2) Already-closed transcript gets NO duplicate synthetic tool_result.
        closed_src = os.path.join(tmp, f"agent-{old_id}-closed.jsonl")
        closed_dst = os.path.join(tmp, f"agent-{new_id}-closed.jsonl")
        with open(closed_src, "w", encoding="utf-8") as f:
            f.write(
                "\n".join(
                    [
                        raw_lines[0],
                        raw_lines[1],
                        f'{{"type":"user","agentId":"{old_id}","uuid":"u2","message":{{"role":"user","content":[{{"type":"tool_result","tool_use_id":"toolu_a","content":"ok"}},{{"type":"tool_result","tool_use_id":"toolu_b","content":"ok"}}]}}}}',
                    ]
                )
                + "\n"
            )
        res2 = subprocess.run([sys.executable, "-c", clone_script, closed_src, closed_dst, old_id, new_id], capture_output=True, text=True)
        assert res2.returncode == 0, f"closed clone failed: {res2.stderr}"
        with open(closed_dst, "r", encoding="utf-8") as f:
            closed_rows = [json.loads(line) for line in f.read().strip().splitlines()]
        assert len(closed_rows) == 3, f"expected 3 rows with no synthetic row, got {len(closed_rows)}"

        # 3) Failed clone (missing src) exits non-zero and leaves neither dst nor dst.tmp.
        bad_dst = os.path.join(tmp, "agent-a3333333333333333.jsonl")
        res3 = subprocess.run(
            [sys.executable, "-c", clone_script, os.path.join(tmp, "missing.jsonl"), bad_dst, old_id, "a3333333333333333"],
            capture_output=True,
            text=True,
        )
        assert res3.returncode != 0
        assert not os.path.exists(bad_dst)
        assert not os.path.exists(bad_dst + ".tmp")

        # 4) Fast meta scanner filters 50 meta files down to only stoppedByUser + killed IDs.
        scan_dir = os.path.join(tmp, "subagents")
        os.makedirs(scan_dir)
        for i in range(48):
            with open(os.path.join(scan_dir, f"agent-anorm{i:04d}.meta.json"), "w", encoding="utf-8") as f:
                json.dump({"description": f"Normal {i}"}, f)
        with open(os.path.join(scan_dir, "agent-astopped1.meta.json"), "w", encoding="utf-8") as f:
            json.dump({"description": "Stopped", "stoppedByUser": True}, f)
        with open(os.path.join(scan_dir, "agent-akilled01.meta.json"), "w", encoding="utf-8") as f:
            json.dump({"description": "Killed in memory"}, f)

        scan_res = subprocess.run([sys.executable, "-c", scan_script, scan_dir, "akilled01"], capture_output=True, text=True)
        assert scan_res.returncode == 0, f"meta scan failed: {scan_res.stderr}"
        scanned = json.loads(scan_res.stdout)
        assert sorted(scanned.keys()) == ["akilled01", "astopped1"], f"unexpected scanned keys: {scanned}"

    print("PASS tests/mods/test-resume-agent-python.py (4/4 assertions)")


if __name__ == "__main__":
    main()
