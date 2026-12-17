import { useQuery } from "@tanstack/react-query";
import { useDeferredValue, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";

import { AccessBadge } from "../components/AccessBadge";
import { DocumentView } from "../components/DocumentView";
import { Drawer } from "../components/Drawer";
import { Notice } from "../components/Notice";
import { api } from "../lib/api";

const departmentName = (d: string) => (d === "hr" ? "HR" : d.charAt(0).toUpperCase() + d.slice(1));

export default function Documents() {
  const { docId } = useParams();
  const navigate = useNavigate();
  const { data, error, isPending } = useQuery({ queryKey: ["documents"], queryFn: api.documents });
  const [query, setQuery] = useState("");
  const [department, setDepartment] = useState("all");
  const needle = useDeferredValue(query).trim().toLowerCase();

  const departments = [...new Set((data ?? []).map((d) => d.department))].sort();
  const rows = (data ?? []).filter(
    (d) =>
      (department === "all" || d.department === department) && `${d.doc_id} ${d.title}`.toLowerCase().includes(needle),
  );

  return (
    <div className="p-5 lg:p-8">
      <title>Documents in TraceVault</title>
      <h1 className="text-2xl font-bold">Documents</h1>
      <p className="mt-1 text-muted">
        {data ? `You can read ${data.length} current documents.` : "Only documents you are allowed to read appear here."}
      </p>

      <div className="mt-6 flex flex-wrap gap-3">
        <input
          type="search"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder="Search by title or code"
          aria-label="Search documents"
          className="field max-w-xs"
        />
        <select
          value={department}
          onChange={(event) => setDepartment(event.target.value)}
          aria-label="Department"
          className="field w-auto"
        >
          <option value="all">All departments</option>
          {departments.map((d) => (
            <option key={d} value={d}>
              {departmentName(d)}
            </option>
          ))}
        </select>
      </div>

      <div className="mt-5">
        {error && <Notice>{error.message}</Notice>}
        {isPending && <p className="text-muted">Loading documents</p>}
        {data && rows.length === 0 && <p className="text-muted">No document matches. Try another word or department.</p>}
        {rows.length > 0 && (
          <div className="overflow-hidden rounded-xl border border-line bg-white">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-line bg-paper">
                <tr>
                  <th className="px-4 py-3 font-semibold">Title</th>
                  <th className="hidden px-4 py-3 font-semibold sm:table-cell">Code</th>
                  <th className="hidden px-4 py-3 font-semibold sm:table-cell">Department</th>
                  <th className="px-4 py-3 font-semibold">Who may read</th>
                  <th className="hidden px-4 py-3 font-semibold md:table-cell">Effective</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {rows.map((d) => (
                  <tr key={d.doc_id} className="hover:bg-paper/60">
                    <td className="px-4 py-3">
                      <Link to={`/documents/${d.doc_id}`} className="font-semibold hover:text-crimson">
                        {d.title}
                      </Link>
                      {/* On a phone the code sits under the title, so the table fits. */}
                      <span className="block text-xs text-muted tabular-nums sm:hidden">{d.doc_id}</span>
                    </td>
                    <td className="hidden px-4 py-3 whitespace-nowrap text-muted tabular-nums sm:table-cell">{d.doc_id}</td>
                    <td className="hidden px-4 py-3 sm:table-cell">{departmentName(d.department)}</td>
                    <td className="px-4 py-3 whitespace-nowrap">
                      <AccessBadge level={d.access_level} />
                    </td>
                    <td className="hidden px-4 py-3 text-muted tabular-nums md:table-cell">{d.effective_date}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {docId && (
        <Drawer title={data?.find((d) => d.doc_id === docId)?.title ?? docId} onClose={() => navigate("/documents")}>
          <DocumentView key={docId} id={docId} />
        </Drawer>
      )}
    </div>
  );
}
