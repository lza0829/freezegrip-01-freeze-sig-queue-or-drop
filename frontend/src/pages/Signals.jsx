import { useEffect, useState } from "react";
import { api } from "../api";

export default function Signals() {
  const [groups, setGroups] = useState([]);
  const [tasks, setTasks] = useState([]);
  const [gid, setGid] = useState("grp-alpha");
  const [tid, setTid] = useState("task-a1");
  const [sig, setSig] = useState("TERM");
  const [rows, setRows] = useState([]);
  const [ledger, setLedger] = useState([]);
  const [sink, setSink] = useState([]);
  const [fate, setFate] = useState("");
  const [err, setErr] = useState("");

  const reload = () => {
    api.signals(gid).then(setRows).catch((e) => setErr(e.message));
    api.ledger(gid).then(setLedger).catch((e) => setErr(e.message));
    api.sink(gid).then(setSink).catch((e) => setErr(e.message));
  };
  useEffect(() => {
    api.groups().then(setGroups);
    api.policy().then((p) => setFate(p.signal_fate));
  }, []);
  useEffect(() => {
    api.tasks(gid).then((t) => {
      setTasks(t);
      if (t[0]) setTid(t[0].id);
    });
    reload();
  }, [gid]);
  const run = async () => {
    setErr("");
    try {
      await api.signal(gid, { task_id: tid, sig });
      reload();
    } catch (e) {
      setErr(e.message);
    }
  };
  return (
    <div className="card">
      <h2>信号积压</h2>
      <p className="muted">
        本页「挂起信号口」是唯一入口：冻结中按听法钉命运进积压簿或沉没井，
        未冻组一律直投。当前挂起窗信号命运：{fate || "读取中…"}
      </p>
      <div className="row">
        <select value={gid} onChange={(e) => setGid(e.target.value)}>
          {groups.map((g) => (
            <option key={g.id} value={g.id}>
              {g.name}
            </option>
          ))}
        </select>
        <select value={tid} onChange={(e) => setTid(e.target.value)}>
          {tasks.map((t) => (
            <option key={t.id} value={t.id}>
              {t.name}
            </option>
          ))}
        </select>
        <select value={sig} onChange={(e) => setSig(e.target.value)}>
          <option>TERM</option>
          <option>HUP</option>
          <option>USR1</option>
        </select>
        <button type="button" onClick={run}>
          投递信号
        </button>
      </div>
      <h3>待投表</h3>
      <table>
        <thead>
          <tr>
            <th>任务</th>
            <th>信号</th>
            <th>状态</th>
            <th>簿/井码</th>
            <th>时间</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.id}>
              <td>{r.task_id}</td>
              <td>{r.sig}</td>
              <td>{r.status}</td>
              <td>{r.ledger_code || r.sink_code || "—"}</td>
              <td>{r.at}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <h3>积压簿</h3>
      <table>
        <thead>
          <tr>
            <th>码</th>
            <th>任务</th>
            <th>信号</th>
            <th>状态</th>
            <th>入簿</th>
            <th>投递</th>
          </tr>
        </thead>
        <tbody>
          {ledger.map((r) => (
            <tr key={r.id}>
              <td>{r.code}</td>
              <td>{r.task_id}</td>
              <td>{r.sig}</td>
              <td>{r.status}</td>
              <td>{r.enqueued_at}</td>
              <td>{r.delivered_at || "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <h3>沉没井</h3>
      <table>
        <thead>
          <tr>
            <th>码</th>
            <th>任务</th>
            <th>信号</th>
            <th>缘由</th>
            <th>沉没</th>
          </tr>
        </thead>
        <tbody>
          {sink.map((r) => (
            <tr key={r.id}>
              <td>{r.code}</td>
              <td>{r.task_id}</td>
              <td>{r.sig}</td>
              <td>{r.reason}</td>
              <td>{r.dropped_at}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {err && <p className="err">{err}</p>}
    </div>
  );
}
