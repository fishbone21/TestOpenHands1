import { FormEvent, ReactNode, useEffect, useState } from "react";
import { Activity, api, ApiError, Card, CardInput, Career, Education, FolderTree, Project } from "../api";
import { folderOptions } from "../cards/labels";
import { navigate } from "../router";

const EMPTY: CardInput = {
  name: "",
  email: null,
  phone: null,
  apply_channel: null,
  applied_on: null,
  folder_id: null,
  gender: null,
  github_url: null,
  gap_override: null,
  educations: [],
  activities: [],
  careers: [],
  projects: [],
};

const newEdu = (): Education => ({ school: "", major: null, gpa: null, gpa_max: null, start_ym: null, graduated_ym: null });
const newAct = (): Activity => ({ kind: "training", name: "", start_ym: null, end_ym: null, description: null });
const newCareer = (): Career => ({ company: "", position: null, start_ym: null, end_ym: null, is_current: false, is_parttime: false, duties: null });
const newProject = (): Project => ({ name: "", summary: null });

function toInput(c: Card): CardInput {
  const { name, email, phone, apply_channel, applied_on, folder_id, gender, github_url, gap_override, educations, activities, careers, projects } = c;
  return { name, email, phone, apply_channel, applied_on, folder_id, gender, github_url, gap_override, educations, activities, careers, projects };
}

/** 빈 문자열은 null로 보낸다 */
const v = (s: string) => (s === "" ? null : s);

/**
 * 인사카드 수동 생성·수정 화면.
 * 3단계에서 파일 업로드와 AI 검토 화면이 이 앞에 붙는다. 수집 금지 항목(사진·생년월일 등)은 입력란이 없다.
 */
export function CardFormPage({ cardId }: { cardId?: number }) {
  const [form, setForm] = useState<CardInput>(EMPTY);
  const [tree, setTree] = useState<FolderTree | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [loaded, setLoaded] = useState(!cardId);

  useEffect(() => {
    api<FolderTree>("GET", "/api/folders").then(setTree).catch(() => undefined);
    if (cardId)
      api<Card>("GET", `/api/cards/${cardId}`)
        .then((c) => {
          setForm(toInput(c));
          setLoaded(true);
        })
        .catch(() => setError("카드를 불러오지 못했습니다."));
  }, [cardId]);

  const set = <K extends keyof CardInput>(k: K, val: CardInput[K]) => setForm((f) => ({ ...f, [k]: val }));
  function listOps<T>(k: "educations" | "activities" | "careers" | "projects", make: () => T) {
    const items = form[k] as unknown as T[];
    return {
      items,
      add: () => set(k, [...items, make()] as never),
      remove: (i: number) => set(k, items.filter((_, j) => j !== i) as never),
      update: (i: number, patch: Partial<T>) => set(k, items.map((it, j) => (j === i ? { ...it, ...patch } : it)) as never),
    };
  }
  const edu = listOps<Education>("educations", newEdu);
  const act = listOps<Activity>("activities", newAct);
  const car = listOps<Career>("careers", newCareer);
  const prj = listOps<Project>("projects", newProject);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      const saved = cardId
        ? await api<Card>("PUT", `/api/cards/${cardId}`, form)
        : await api<Card>("POST", "/api/cards", form);
      navigate(`/cards/${saved.id}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "저장하지 못했습니다.");
    } finally {
      setBusy(false);
    }
  };

  if (!loaded) return <section>{error ? <p className="error">{error}</p> : <p className="muted">불러오는 중…</p>}</section>;

  return (
    <section className="card-form">
      <h2>{cardId ? "인사카드 수정" : "인사카드 생성"}</h2>
      {!cardId && <p className="muted small">파일 업로드와 AI 자동 입력은 다음 단계에서 제공됩니다. 지금은 직접 입력해 저장합니다. 새 카드는 '지원중' 상태로 만들어집니다.</p>}
      <form onSubmit={submit}>
        <fieldset>
          <legend>기본 정보</legend>
          <div className="grid">
            <Field label="이름 *"><input value={form.name} onChange={(e) => set("name", e.target.value)} required maxLength={100} /></Field>
            <Field label="이메일"><input type="email" value={form.email ?? ""} onChange={(e) => set("email", v(e.target.value))} /></Field>
            <Field label="전화번호"><input value={form.phone ?? ""} onChange={(e) => set("phone", v(e.target.value))} placeholder="010-0000-0000" /></Field>
            <Field label="지원 경로"><input value={form.apply_channel ?? ""} onChange={(e) => set("apply_channel", v(e.target.value))} placeholder="예: 채용 사이트, 추천" /></Field>
            <Field label="지원일"><input type="date" value={form.applied_on ?? ""} onChange={(e) => set("applied_on", v(e.target.value))} /></Field>
            <Field label="지원 포지션(폴더)">
              <select value={form.folder_id ?? ""} onChange={(e) => set("folder_id", e.target.value ? Number(e.target.value) : null)}>
                <option value="">미분류</option>
                {tree && folderOptions(tree.folders).map((o) => <option key={o.id} value={o.id}>{o.label}</option>)}
              </select>
            </Field>
            <Field label="성별">
              <select value={form.gender ?? ""} onChange={(e) => set("gender", (e.target.value || null) as CardInput["gender"])}>
                <option value="">미입력</option>
                <option value="남">남</option>
                <option value="여">여</option>
              </select>
            </Field>
            <Field label="GitHub 링크"><input value={form.github_url ?? ""} onChange={(e) => set("github_url", v(e.target.value))} placeholder="https://github.com/…" /></Field>
          </div>
        </fieldset>

        <fieldset>
          <legend>학력 <button type="button" className="link small" onClick={edu.add}>+ 추가</button></legend>
          {edu.items.map((it, i) => (
            <div className="row-item" key={i}>
              <input aria-label="학교명" placeholder="학교명 *" value={it.school} onChange={(e) => edu.update(i, { school: e.target.value })} required />
              <input aria-label="전공" placeholder="전공" value={it.major ?? ""} onChange={(e) => edu.update(i, { major: v(e.target.value) })} />
              <input aria-label="성적" placeholder="평점" className="w-s" value={it.gpa ?? ""} onChange={(e) => edu.update(i, { gpa: v(e.target.value) })} />
              <span>/</span>
              <input aria-label="만점" placeholder="만점" className="w-s" value={it.gpa_max ?? ""} onChange={(e) => edu.update(i, { gpa_max: v(e.target.value) })} />
              <input aria-label="입학 연월" type="month" value={it.start_ym ?? ""} onChange={(e) => edu.update(i, { start_ym: v(e.target.value) })} />
              <span>~</span>
              <input aria-label="졸업 연월" type="month" value={it.graduated_ym ?? ""} onChange={(e) => edu.update(i, { graduated_ym: v(e.target.value) })} />
              <button type="button" className="link small" onClick={() => edu.remove(i)}>삭제</button>
            </div>
          ))}
        </fieldset>

        <fieldset>
          <legend>기타 이력 <button type="button" className="link small" onClick={act.add}>+ 추가</button></legend>
          {act.items.map((it, i) => (
            <div className="row-item" key={i}>
              <select aria-label="구분" value={it.kind} onChange={(e) => act.update(i, { kind: e.target.value as Activity["kind"] })}>
                <option value="training">교육기관(학원·부트캠프)</option>
                <option value="activity">특별활동</option>
              </select>
              <input aria-label="이름" placeholder="이름 *" value={it.name} onChange={(e) => act.update(i, { name: e.target.value })} required />
              <input aria-label="시작 연월" type="month" value={it.start_ym ?? ""} onChange={(e) => act.update(i, { start_ym: v(e.target.value) })} />
              <span>~</span>
              <input aria-label="종료 연월" type="month" value={it.end_ym ?? ""} onChange={(e) => act.update(i, { end_ym: v(e.target.value) })} />
              <input aria-label="내용" placeholder="내용" className="grow" value={it.description ?? ""} onChange={(e) => act.update(i, { description: v(e.target.value) })} />
              <button type="button" className="link small" onClick={() => act.remove(i)}>삭제</button>
            </div>
          ))}
        </fieldset>

        <fieldset>
          <legend>경력 <button type="button" className="link small" onClick={car.add}>+ 추가</button> <span className="muted small">저장하면 최신순으로 정렬됩니다.</span></legend>
          {car.items.map((it, i) => (
            <div className="row-item wrap" key={i}>
              <input aria-label="회사명" placeholder="회사명 *" value={it.company} onChange={(e) => car.update(i, { company: e.target.value })} required />
              <input aria-label="보직" placeholder="보직" value={it.position ?? ""} onChange={(e) => car.update(i, { position: v(e.target.value) })} />
              <input aria-label="시작 연월" type="month" value={it.start_ym ?? ""} onChange={(e) => car.update(i, { start_ym: v(e.target.value) })} />
              <span>~</span>
              <input aria-label="종료 연월" type="month" disabled={it.is_current} value={it.end_ym ?? ""} onChange={(e) => car.update(i, { end_ym: v(e.target.value) })} />
              <label className="check"><input type="checkbox" checked={it.is_current} onChange={(e) => car.update(i, { is_current: e.target.checked, end_ym: e.target.checked ? null : it.end_ym })} /> 재직 중</label>
              <label className="check"><input type="checkbox" checked={it.is_parttime} onChange={(e) => car.update(i, { is_parttime: e.target.checked })} /> 아르바이트</label>
              <input aria-label="주요 업무" placeholder="주요 업무" className="grow" value={it.duties ?? ""} onChange={(e) => car.update(i, { duties: v(e.target.value) })} />
              <button type="button" className="link small" onClick={() => car.remove(i)}>삭제</button>
            </div>
          ))}
        </fieldset>

        <fieldset>
          <legend>개발자 정보 · 주요 프로젝트 <button type="button" className="link small" onClick={prj.add}>+ 추가</button></legend>
          {prj.items.map((it, i) => (
            <div className="row-item" key={i}>
              <input aria-label="프로젝트명" placeholder="프로젝트명 *" value={it.name} onChange={(e) => prj.update(i, { name: e.target.value })} required />
              <input aria-label="핵심 요약" placeholder="핵심 요약" className="grow" value={it.summary ?? ""} onChange={(e) => prj.update(i, { summary: v(e.target.value) })} />
              <button type="button" className="link small" onClick={() => prj.remove(i)}>삭제</button>
            </div>
          ))}
        </fieldset>

        <fieldset>
          <legend>공백 기간</legend>
          <p className="muted small">학력·교육기관·경력 기간으로 자동 계산합니다(참고용). 계산과 다르면 아래에 직접 적으세요. 적은 내용이 우선 표시됩니다.</p>
          <textarea rows={2} value={form.gap_override ?? ""} onChange={(e) => set("gap_override", v(e.target.value))} placeholder="예: 2019.03~2020.08 군 복무" />
        </fieldset>

        {error && <p className="error" role="alert">{error}</p>}
        <div className="form-actions">
          <button disabled={busy}>{busy ? "저장 중…" : "저장"}</button>
          <button type="button" className="secondary" onClick={() => navigate(cardId ? `/cards/${cardId}` : "/cards")}>취소</button>
        </div>
      </form>
    </section>
  );
}

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="field">
      <span>{label}</span>
      {children}
    </label>
  );
}
