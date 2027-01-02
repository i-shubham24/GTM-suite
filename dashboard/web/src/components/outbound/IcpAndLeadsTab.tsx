"use client";

import { useCallback, useEffect, useState } from "react";
import { CheckCircle2, Globe, Plus, Search, ShieldAlert, Trash2, Upload, Users } from "lucide-react";
import {
  Button,
  Card,
  DataTable,
  EmptyState,
  IconCircleButton,
  ModalForm,
  Panel,
  PillTabs,
  StatusPill,
  TextField,
  type DataColumn,
  TINT_BG,
} from "@/components/ui";
import outboundApi, { type IcpInput, type IcpTarget, type OutboundLeadRow } from "./outboundApi";
import { errorText, Notice, ScorePill, SELECT_CLASS, TruthChips, type PushToast } from "./shared";

interface Props {
  clientId: string;
  toast: PushToast;
  refreshKey: number;
  onChanged: () => void;
}

const EMPTY_ICP: IcpInput = {
  name: "",
  industries: "Software, SaaS, E-commerce, Digital Agencies",
  regions: "United States, United Kingdom, Canada, Australia, India",
  titles: "Founder, CTO, Head of Engineering, Operations Director",
  size_bands: ["11,50", "51,200"],
  signals: "hiring React developer, Shopify store build, web app delivery, freelance bottlenecks",
  exclude_keywords: "student, intern, job seeker",
};

const LEAD_STATUS_TABS = [
  { id: "qualified", label: "Ready to email" },
  { id: "skipped", label: "Dropped / Skipped" },
  { id: "all", label: "All leads" },
];

export default function IcpAndLeadsTab({ clientId, toast, refreshKey, onChanged }: Props) {
  const [icps, setIcps] = useState<IcpTarget[]>([]);
  const [sizeBands, setSizeBands] = useState<string[]>([]);
  const [selectedIcpId, setSelectedIcpId] = useState<number | null>(null);
  const [leads, setLeads] = useState<OutboundLeadRow[]>([]);
  const [counts, setCounts] = useState<Record<string, number>>({});
  const [statusFilter, setStatusFilter] = useState("qualified");
  const [verifiedOnly, setVerifiedOnly] = useState(false);

  const [modalOpen, setModalOpen] = useState(false);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [form, setForm] = useState<IcpInput>(EMPTY_ICP);
  const [importOpen, setImportOpen] = useState(false);
  const [importText, setImportText] = useState("");
  const [importVerified, setImportVerified] = useState(true);
  const [busy, setBusy] = useState(false);
  const [pulling, setPulling] = useState(false);
  const [webPulling, setWebPulling] = useState(false);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      const [icpRes, leadRes] = await Promise.all([
        outboundApi.icps(clientId),
        outboundApi.leads(clientId, {
          status: statusFilter,
          verified_only: verifiedOnly,
        }),
      ]);
      setIcps(icpRes.icps);
      setSizeBands(icpRes.size_bands);
      setLeads(leadRes.leads);
      setCounts(leadRes.counts);
      if (icpRes.icps.length > 0 && selectedIcpId === null) {
        setSelectedIcpId(icpRes.icps[0].id);
      }
      setError("");
    } catch (e) {
      setError(errorText(e));
    }
  }, [clientId, statusFilter, verifiedOnly, selectedIcpId]);

  useEffect(() => {
    void load();
  }, [load, refreshKey]);

  const openNewIcp = () => {
    setEditingId(null);
    setForm(EMPTY_ICP);
    setModalOpen(true);
  };

  const openEditIcp = (icp: IcpTarget) => {
    setEditingId(icp.id);
    setForm({
      name: icp.name,
      industries: icp.industries.join(", "),
      regions: icp.regions.join(", "),
      titles: icp.titles.join(", "),
      size_bands: icp.size_bands,
      signals: icp.signals.join(", "),
      exclude_keywords: icp.exclude_keywords.join(", "),
    });
    setModalOpen(true);
  };

  const saveIcp = async () => {
    setBusy(true);
    try {
      if (editingId !== null) {
        await outboundApi.updateIcp(clientId, editingId, form);
        toast({ title: "ICP updated", tone: "done" });
      } else {
        const created = await outboundApi.createIcp(clientId, form);
        setSelectedIcpId(created.id);
        toast({ title: "ICP saved", tone: "done" });
      }
      setModalOpen(false);
      await load();
      onChanged();
    } catch (e) {
      toast({ title: "Could not save ICP", message: errorText(e), tone: "waiting" });
    } finally {
      setBusy(false);
    }
  };

  const removeIcp = async (icp: IcpTarget) => {
    if (!window.confirm(`Delete ICP "${icp.name}"? Already pulled leads remain.`)) return;
    setBusy(true);
    try {
      await outboundApi.deleteIcp(clientId, icp.id);
      if (selectedIcpId === icp.id) setSelectedIcpId(null);
      toast({ title: "ICP deleted", tone: "done" });
      await load();
      onChanged();
    } catch (e) {
      toast({ title: "Could not delete ICP", message: errorText(e), tone: "waiting" });
    } finally {
      setBusy(false);
    }
  };

  const pullAndVerify = async () => {
    setPulling(true);
    try {
      const res = await outboundApi.discoverLeads(clientId, {
        icp_id: selectedIcpId,
        limit: 25,
      });
      toast({
        title: "Lead pull finished",
        message: res.summary,
        tone: "done",
      });
      await load();
      onChanged();
    } catch (e) {
      toast({ title: "Lead pull failed", message: errorText(e), tone: "waiting" });
    } finally {
      setPulling(false);
    }
  };

  const findCompaniesWeb = async () => {
    setWebPulling(true);
    try {
      const res = await outboundApi.discoverWebLeads(clientId, {
        icp_id: selectedIcpId,
        limit: 6,
      });
      toast({
        title: `Scanned ${res.discovered_sites ?? 0} real website(s)`,
        message: res.summary,
        tone: "done",
      });
      await load();
      onChanged();
    } catch (e) {
      toast({ title: "Web discovery failed", message: errorText(e), tone: "waiting" });
    } finally {
      setWebPulling(false);
    }
  };

  const importLeads = async () => {
    const lines = importText
      .split(/\r?\n/)
      .map((l) => l.trim())
      .filter((l) => l && !l.toLowerCase().startsWith("email,"));
    const selectedIcp = icps.find((x) => x.id === selectedIcpId) ?? icps[0];
    const prospects: Array<Record<string, unknown>> = [];
    for (const line of lines) {
      const parts = line.includes("\t") ? line.split("\t") : line.split(",");
      const email = (parts[0] ?? "").trim();
      if (!email.includes("@")) continue;
      const domain = email.split("@")[1] ?? "";
      const name = (parts[1] ?? "").trim();
      const company = (parts[2] ?? domain.split(".")[0] ?? "Company").trim();
      const title = (parts[3] ?? "").trim();
      const website = (parts[4] ?? (domain ? `https://${domain}` : "")).trim();
      const note = (parts[5] ?? "").trim();
      prospects.push({
        email,
        name,
        company_name: company,
        title,
        website,
        industry: selectedIcp?.industries?.[0] ?? "",
        signals: note || selectedIcp?.signals?.[0] || `${company} outbound target`,
        email_verified: importVerified,
        email_status: importVerified ? "verified" : "unverified",
      });
    }
    if (prospects.length === 0) {
      toast({ title: "No valid emails found", message: "Paste at least one line starting with an email address.", tone: "waiting" });
      return;
    }
    setBusy(true);
    try {
      const res = await outboundApi.discoverLeads(clientId, {
        icp_id: selectedIcpId,
        prospects,
        limit: Math.min(100, prospects.length),
      });
      toast({ title: `Imported ${prospects.length} lead(s)`, message: res.summary, tone: "done" });
      setImportText("");
      setImportOpen(false);
      await load();
      onChanged();
    } catch (e) {
      toast({ title: "Import failed", message: errorText(e), tone: "waiting" });
    } finally {
      setBusy(false);
    }
  };

  const toggleBand = (band: string) => {
    const cur = Array.isArray(form.size_bands) ? form.size_bands : [];
    const next = cur.includes(band) ? cur.filter((b) => b !== band) : [...cur, band];
    setForm({ ...form, size_bands: next });
  };

  const columns: DataColumn<OutboundLeadRow>[] = [
    {
      key: "company",
      header: "Company & Contact",
      render: (r) => (
        <div className="min-w-[125px] max-w-[175px] whitespace-normal lg:max-w-[240px] 2xl:max-w-[175px]">
          <p className="truncate font-semibold text-[var(--gtm-ink)]">{r.company_name}</p>
          <p className="truncate text-xs text-[var(--gtm-muted)]">
            {r.contact_name || "Contact"} {r.contact_title ? `(${r.contact_title})` : ""}
          </p>
          <p className="truncate text-[11px] text-[var(--gtm-muted)]">{r.contact_email || "No email"}</p>
        </div>
      ),
    },
    {
      key: "verify",
      header: "Verification & Dedup",
      render: (r) => (
        <div className="min-w-[100px] max-w-[210px] space-y-1 whitespace-normal break-words">
          <div className="flex flex-wrap gap-1.5">
            {r.email_verified ? (
              <StatusPill tone="good" size="sm">Verified</StatusPill>
            ) : (
              <StatusPill tone="danger" size="sm">{r.email_status || "Unverified"}</StatusPill>
            )}
            {r.suppressed && <StatusPill tone="danger" size="sm">Suppressed</StatusPill>}
            {r.dedup_matched && <StatusPill tone="waiting" size="sm">Duplicate domain</StatusPill>}
          </div>
          {r.dedup_note && <p className="line-clamp-2 text-[11px] text-[var(--gtm-muted)]" title={r.dedup_note}>{r.dedup_note}</p>}
        </div>
      ),
    },
    {
      key: "facts",
      header: "Website Facts & Signals",
      hideOnMobile: true,
      render: (r) => (
        <div className="min-w-[130px] max-w-[320px] space-y-1 whitespace-normal 2xl:max-w-[185px]">
          <p className="line-clamp-2 break-words text-xs text-[var(--gtm-ink)]">{r.facts[0] || r.signals || "No facts captured"}</p>
          <TruthChips origin={r.origin} aiMode={r.ai_mode} />
        </div>
      ),
    },
    {
      key: "score",
      header: "Fit Score",
      render: (r) => (
        <div className="min-w-[95px] space-y-1">
          <ScorePill score={r.score} />
          <p className="max-w-[130px] truncate text-[11px] text-[var(--gtm-muted)]">{r.reasons[0] || r.status}</p>
        </div>
      ),
    },
  ];

  const totalLeads = Object.values(counts).reduce((a, b) => a + b, 0);

  return (
    <div className="space-y-6">
      {error && <Notice tone="warning">{error}</Notice>}

      {/* Side by side only on wide screens; below 1536px the ICP list sits above a full-width table. */}
      <div className="grid gap-6 2xl:grid-cols-[minmax(280px,315px)_minmax(0,1fr)]">
        <Panel
          tone="sand"
          title="Ideal Customer Profiles"
          subtitle="Who you want to reach."
          actions={<IconCircleButton icon={Plus} label="New ICP" onClick={openNewIcp} />}
        >
          {icps.length === 0 ? (
            <EmptyState
              icon={Users}
              title="No ICP saved yet"
              description="Add an ICP target so Apollo search knows which buyers to pull."
              action={{ label: "Create first ICP", onClick: openNewIcp }}
            />
          ) : (
            <ul className="grid gap-3 md:grid-cols-2 2xl:grid-cols-1">
              {icps.map((icp) => {
                const selected = selectedIcpId === icp.id;
                return (
                  <li key={icp.id}>
                    <Card padding="md" compact>
                      {/* The title gets the card's full width (the column is narrow at 1280px); Edit / Delete sit in their own row below. */}
                      <div>
                        <button
                          type="button"
                          onClick={() => setSelectedIcpId(icp.id)}
                          className="block w-full min-w-0 text-left"
                        >
                          <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                            <p className="min-w-0 basis-full text-sm font-semibold text-[var(--gtm-ink)]">{icp.name}</p>
                            {selected && <StatusPill tone="done" size="sm">Selected</StatusPill>}
                          </div>
                          <p className="mt-1 text-xs text-[var(--gtm-muted)]">
                            Titles: {icp.titles.join(", ") || "Any"}
                          </p>
                          <p className="mt-0.5 text-[11px] text-[var(--gtm-muted)]">
                            Geo: {icp.regions.join(", ") || "Global"} | Headcount: {icp.size_bands.join(" / ") || "Any"}
                          </p>
                        </button>
                        <div className="mt-2 flex items-center justify-end gap-1">
                          <Button size="sm" variant="ghost" onClick={() => openEditIcp(icp)}>Edit</Button>
                          <IconCircleButton icon={Trash2} size="sm" label={`Delete ${icp.name}`} onClick={() => void removeIcp(icp)} />
                        </div>
                      </div>
                      {icp.signals.length > 0 && (
                        <div className="mt-2.5 flex flex-wrap gap-1.5">
                          {icp.signals.slice(0, 4).map((sig) => (
                            <span
                              key={sig}
                              className={`rounded-full px-2.5 py-0.5 text-[11px] text-[var(--gtm-ink)] ${TINT_BG.blue}`}
                            >
                              {sig}
                            </span>
                          ))}
                        </div>
                      )}
                    </Card>
                  </li>
                );
              })}
            </ul>
          )}

          <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-[var(--gtm-hairline)] pt-4">
            <p className="text-xs text-[var(--gtm-muted)]">
              Find companies on the web, or pull from Apollo.
            </p>
            <div className="flex flex-wrap items-center gap-2">
              <Button variant="secondary" icon={Globe} disabled={webPulling || pulling} onClick={() => void findCompaniesWeb()}>
                {webPulling ? "Reading websites..." : "Find companies (Web)"}
              </Button>
              <Button icon={Search} disabled={pulling || webPulling} onClick={() => void pullAndVerify()}>
                {pulling ? "Pulling & verifying..." : "Pull & verify leads"}
              </Button>
            </div>
          </div>
        </Panel>

        <Panel
          title="Discovered & Verified Leads"
          subtitle="Only verified, de-duplicated emails can enter a campaign."
          center={
            <PillTabs
              label="Lead filter"
              size="sm"
              active={statusFilter}
              onChange={setStatusFilter}
              tabs={LEAD_STATUS_TABS.map((t) => ({
                ...t,
                count: t.id === "all" ? totalLeads : counts[t.id] ?? 0,
              }))}
            />
          }
          actions={
            <div className="flex flex-wrap items-center gap-2">
              <Button size="sm" variant="secondary" icon={Upload} onClick={() => setImportOpen(true)}>
                Import / Paste leads
              </Button>
              <Button
                size="sm"
                variant={verifiedOnly ? "primary" : "secondary"}
                icon={verifiedOnly ? CheckCircle2 : ShieldAlert}
                onClick={() => setVerifiedOnly((v) => !v)}
              >
                {verifiedOnly ? "Verified only: ON" : "Show all statuses"}
              </Button>
            </div>
          }
        >
          {leads.length === 0 ? (
            <EmptyState
              icon={Search}
              title="No leads in this view"
              description="Run 'Pull & verify leads' to search Apollo, enrich website facts, verify emails, and score fit."
              action={{ label: "Pull & verify leads", onClick: () => void pullAndVerify() }}
            />
          ) : (
            <DataTable
              caption="Outbound leads"
              columns={columns}
              rows={leads}
              getRowId={(r) => String(r.find_id)}
              emptyText="No leads match this filter."
            />
          )}
        </Panel>
      </div>

      <ModalForm
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        title={editingId !== null ? "Edit ICP" : "New ICP Target"}
        description="Define who to search in Apollo. Comma-separated values are supported."
        submitLabel={busy ? "Saving..." : "Save ICP"}
        submitDisabled={busy || !form.name.trim() || !String(form.titles).trim()}
        onSubmit={() => void saveIcp()}
        width={560}
      >
        <div className="space-y-3">
          <TextField
            label="ICP Name"
            value={form.name}
            onChange={(e) => setForm({ ...form, name: e.target.value })}
            placeholder="UK Multi-Site Clinics"
          />
          <TextField
            label="Job Titles (required)"
            value={Array.isArray(form.titles) ? form.titles.join(", ") : form.titles}
            onChange={(e) => setForm({ ...form, titles: e.target.value })}
            placeholder="Head of Operations, COO, Operations Director"
          />
          <div className="grid gap-3 sm:grid-cols-2">
            <TextField
              label="Industries"
              value={Array.isArray(form.industries) ? form.industries.join(", ") : form.industries}
              onChange={(e) => setForm({ ...form, industries: e.target.value })}
              placeholder="Healthcare, Logistics"
            />
            <TextField
              label="Regions (Geo)"
              value={Array.isArray(form.regions) ? form.regions.join(", ") : form.regions}
              onChange={(e) => setForm({ ...form, regions: e.target.value })}
              placeholder="United States, United Kingdom"
            />
          </div>
          <div>
            <p className="mb-1.5 px-1 text-xs font-medium text-[var(--gtm-muted)]">Headcount Bands</p>
            <div className="flex flex-wrap gap-1.5">
              {(sizeBands.length > 0 ? sizeBands : ["11,50", "51,200", "201,500", "501,1000"]).map((band) => {
                const active = Array.isArray(form.size_bands) && form.size_bands.includes(band);
                return (
                  <button
                    key={band}
                    type="button"
                    onClick={() => toggleBand(band)}
                    className={`rounded-full border px-3 py-1 text-xs font-semibold ${
                      active
                        ? "border-slate-900 bg-slate-900 text-white dark:border-white dark:bg-white dark:text-slate-950"
                        : "border-[var(--gtm-hairline)] bg-[var(--gtm-glass-strong)] text-[var(--gtm-ink)]"
                    }`}
                  >
                    {band.replace(",", "-")}
                  </button>
                );
              })}
            </div>
          </div>
          <TextField
            label="Pain Triggers & Signals"
            value={Array.isArray(form.signals) ? form.signals.join(", ") : form.signals ?? ""}
            onChange={(e) => setForm({ ...form, signals: e.target.value })}
            placeholder="spreadsheet handoffs, hiring coordinators"
          />
          <TextField
            label="Exclude Keywords"
            value={Array.isArray(form.exclude_keywords) ? form.exclude_keywords.join(", ") : form.exclude_keywords ?? ""}
            onChange={(e) => setForm({ ...form, exclude_keywords: e.target.value })}
            placeholder="student, intern, agency"
          />
        </div>
      </ModalForm>

      <ModalForm
        open={importOpen}
        onClose={() => setImportOpen(false)}
        title="Import or paste email leads"
        description="One lead per line: email, name, company, title, website (comma or tab separated). Gate 1 dedup, website enrichment, and fit scoring run automatically."
        submitLabel={busy ? "Importing..." : "Import & score leads"}
        submitDisabled={busy || !importText.trim()}
        onSubmit={() => void importLeads()}
        width={580}
      >
        <div className="space-y-4">
          <TextField
            label="Leads (email, name, company, title, website)"
            multiline
            rows={6}
            value={importText}
            onChange={(e) => setImportText(e.target.value)}
            placeholder={"alex@acme-saas.io, Alex Rivera, Acme SaaS, CTO, https://acme-saas.io\npriya@craftshop.co, Priya Nair, CraftShop, Founder"}
          />
          <label className="flex items-center gap-2 text-xs font-medium text-[var(--gtm-ink)]">
            <input
              type="checkbox"
              checked={importVerified}
              onChange={(e) => setImportVerified(e.target.checked)}
            />
            Treat pasted emails as verified (skip Hunter check)
          </label>
        </div>
      </ModalForm>
    </div>
  );
}
