import { useEffect, useState } from "react";
import { api } from "../api";

export default function ThawAction() {
  const [groups, setGroups] = useState([]);
  const [gid, setGid] = useState("grp-alpha");
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  useEffect(() => {
    api.groups().then((g) => {
      setGroups(g);
      if (g[0]) setGid(g[0].id);
    });
  }, []);
  const run = async () => {
    setErr("");
    setMsg("");
    try {
      const r = await api.thaw(gid);
      const d = r?.delivered?.length ?? 0;
      const s = r?.sunk?.length ?? 0;
      setMsg(
        `${gid} 已解冻；积压簿投递 ${d} 笔，沉没井留 ${s} 笔未投递`
      );
    } catch (e) {
      setErr(e.message);
    }
  };
  return (
    <div className="card">
      <h2>解冻手</h2>
      <div className="row">
        <select value={gid} onChange={(e) => setGid(e.target.value)}>
          {groups.map((g) => (
            <option key={g.id} value={g.id}>
              {g.name}
            </option>
          ))}
        </select>
        <button type="button" onClick={run}>
          解冻整组
        </button>
      </div>
      {msg && <p className="okmsg">{msg}</p>}
      {err && <p className="err">{err}</p>}
    </div>
  );
}
