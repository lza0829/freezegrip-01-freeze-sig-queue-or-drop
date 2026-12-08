import { useEffect, useState } from "react";
import { api } from "../api";

export default function Verify() {
  const [v, setV] = useState(null);
  const [err, setErr] = useState("");
  const load = () => api.verify().then(setV).catch((e) => setErr(e.message));
  useEffect(() => {
    load();
  }, []);
  return (
    <div className="card">
      <h2>冻组合缝</h2>
      <div className="row">
        <button type="button" onClick={load}>
          重核
        </button>
      </div>
      {v && (
        <>
          <p>
            合缝结果：
            <span className={`tag ${v.ok ? "ok" : "bad"}`}>{v.ok ? "一致" : "撕裂"}</span>
          </p>
          {v.issues?.length > 0 && (
            <ul>
              {v.issues.map((i) => (
                <li key={i}>{i}</li>
              ))}
            </ul>
          )}
          <h3>积压簿</h3>
          <table>
            <thead>
              <tr>
                <th>组</th>
                <th>码</th>
                <th>任务</th>
                <th>状态</th>
                <th>投递</th>
              </tr>
            </thead>
            <tbody>
              {(v.ledger || []).map((r) => (
                <tr key={r.id}>
                  <td>{r.group_id}</td>
                  <td>{r.code}</td>
                  <td>{r.task_id}</td>
                  <td>{r.status}</td>
                  <td>{r.delivered_at || "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <h3>沉没井</h3>
          <table>
            <thead>
              <tr>
                <th>组</th>
                <th>码</th>
                <th>任务</th>
                <th>状态</th>
              </tr>
            </thead>
            <tbody>
              {(v.sink || []).map((r) => (
                <tr key={r.id}>
                  <td>{r.group_id}</td>
                  <td>{r.code}</td>
                  <td>{r.task_id}</td>
                  <td>{r.status}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
      {err && <p className="err">{err}</p>}
    </div>
  );
}
