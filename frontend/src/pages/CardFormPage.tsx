import { FormEvent, ReactNode, useEffect, useState } from "react";
import { api, ApiError, Card, CardCreateInput, CardInput, Career, DocType, Education, upload } from "../api";
import { DropZone } from "../cards/FilesPanel";
import { DOC_TYPE_LABEL, EMPLOYMENT_TYPE_LABEL, fmtSize, todayStr } from "../cards/labels";
import { departmentOptions, useDepartments } from "../cards/useDepartments";
import { navigate } from "../router";

const EMPTY: CardCreateInput = {
  name: "",
  employee_no: null,
  email: null,
  phone: null,
  gender: null,
  employment_type: "regular",
  memo: null,
  educations: [],
  careers: [],
  hired_on: todayStr(),
  department: "",
  position: "",
};

const newEdu = (): Education => ({ school: "", major: null, graduated_ym: null });
const newCareer = (): Career => ({ company: "", position: null, start_ym: null, end_ym: null });

function toInput(c: Card): CardInput {
  const { name, employee_no, email, phone, gender, employment_type, memo, educations, careers } = c;
  return { name, employee_no, email, phone, gender, employment_type, memo, educations, careers };
}

/** 빈 문자열은 null로 보낸다 */
const v = (s: string) => (s === "" ? null : s);

type Pending = { file: File; doc_type: DocType };

/**
 * 직원 등록·기본 정보 수정.
 * 등록 시 입사일·부서·보직이 필수이며 카드는 재직 상태로 만들어진다. 이력서 등 입사 서류를 끌어다 놓아 함께 첨부한다.
 * 수집 금지 항목(주민등록번호·사진 등)은 입력란이 없다.
 */
export function CardFormPage({ cardId }: { cardId?: number }) {
  const [form, setForm] = useState<CardCreateInput>(EMPTY);
  const departments = useDepartments();
  const [pending, setPending] = useState<Pending[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [loaded, setLoaded] = useState(!cardId);

  useEffect(() => {
    if (cardId)
      api<Card>("GET", `/api/cards/${cardId}`)
        .then((c) => {
          setForm({ ...EMPTY, ...toInput(c) });
          setLoaded(true);
        })
        .catch(() => setError("카드를 불러오지 못했습니다."));
  }, [cardId]);

  const set = <K extends keyof CardCreateInput>(k: K, val: CardCreateInput[K]) => setForm((f) => ({ ...f, [k]: val }));
  function listOps<T>(k: "educations" | "careers", make: () => T) {
    const items = form[k] as unknown as T[];
    return {
      items,
      add: () => set(k, [...items, make()] as never),
      remove: (i: number) => set(k, items.filter((_, j) => j !== i) as never),
      update: (i: number, patch: Partial<T>) => set(k, items.map((it, j) => (j === i ? { ...it, ...patch } : it)) as never),
    };
  }
  const edu = listOps<Education>("educations", newEdu);
  const car = listOps<Career>("careers", newCareer);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      if (cardId) {
        const { hired_on: _h, department: _d, position: _p, ...base } = form;
        void _h; void _d; void _p;
        await api<Card>("PUT", `/api/cards/${cardId}`, base);
        navigate(`/cards/${cardId}`);
        return;
      }
      const saved = await api<Card>("POST", "/api/cards", form);
      const fails: string[] = [];
      for (const p of pending) {
        try {
          await upload(`/api/cards/${saved.id}/files`, p.file, { category: "onboarding", doc_type: p.doc_type });
        } catch (err) {
          fails.push(`${p.file.name}: ${err instanceof ApiError ? err.message : "올리지 못했습니다."}`);
        }
      }
      if (fails.length) window.alert(`직원은 등록했지만 일부 파일을 올리지 못했습니다.\n${fails.join("\n")}`);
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
      <h2>{cardId ? "기본 정보 수정" : "직원 등록"}</h2>
      {!cardId && <p className="muted small">채용이 끝난 직원만 등록합니다. 카드는 '재직' 상태로 만들어집니다.</p>}
      <form onSubmit={submit}>
        <fieldset>
          <legend>기본 정보</legend>
          <div className="grid">
            <Field label="이름 *"><input value={form.name} onChange={(e) => set("name", e.target.value)} required maxLength={100} /></Field>
            <Field label="사번"><input value={form.employee_no ?? ""} onChange={(e) => set("employee_no", v(e.target.value))} maxLength={30} /></Field>
            <Field label="회사 이메일"><input type="email" value={form.email ?? ""} onChange={(e) => set("email", v(e.target.value))} /></Field>
            <Field label="전화번호"><input value={form.phone ?? ""} onChange={(e) => set("phone", v(e.target.value))} placeholder="010-0000-0000" /></Field>
            <Field label="성별(선택)">
              <select value={form.gender ?? ""} onChange={(e) => set("gender", (e.target.value || null) as CardInput["gender"])}>
                <option value="">미입력</option>
                <option value="남">남</option>
                <option value="여">여</option>
              </select>
            </Field>
            <Field label="고용 형태">
              <select value={form.employment_type} onChange={(e) => set("employment_type", e.target.value as CardInput["employment_type"])}>
                {Object.entries(EMPLOYMENT_TYPE_LABEL).map(([k, label]) => <option key={k} value={k}>{label}</option>)}
              </select>
            </Field>
          </div>
        </fieldset>

        {!cardId && (
          <fieldset>
            <legend>재직 정보</legend>
            <div className="grid">
              <Field label="입사일 *"><input type="date" value={form.hired_on} onChange={(e) => set("hired_on", e.target.value)} required /></Field>
              <Field label="부서 *">
                <select value={form.department} onChange={(e) => set("department", e.target.value)} required>
                  <option value="">선택</option>
                  {departmentOptions(departments).map((d) => <option key={d} value={d}>{d}</option>)}
                </select>
              </Field>
              <Field label="보직·직급 *"><input value={form.position} onChange={(e) => set("position", e.target.value)} required maxLength={100} /></Field>
            </div>
            {departments.length === 0 && <p className="muted small">부서가 없습니다. 설정 &gt; 부서 목록에서 먼저 추가하세요.</p>}
          </fieldset>
        )}

        {!cardId && (
          <fieldset>
            <legend>입사 서류</legend>
            <p className="muted small">이력서, 자기소개서, 포트폴리오, 면접평가 파일 등. 원본 그대로 암호화해 보관하며 내용을 자동으로 읽지 않습니다.</p>
            <DropZone label="파일을 끌어다 놓거나 눌러서 선택" onFiles={(fs) => setPending((p) => [...p, ...fs.map((file) => ({ file, doc_type: "resume" as DocType }))])} />
            {pending.map((p, i) => (
              <div className="row-item" key={i}>
                <select aria-label="서류 종류" value={p.doc_type} onChange={(e) => setPending((all) => all.map((x, j) => (j === i ? { ...x, doc_type: e.target.value as DocType } : x)))}>
                  {Object.entries(DOC_TYPE_LABEL).map(([k, label]) => <option key={k} value={k}>{label}</option>)}
                </select>
                <span>{p.file.name}</span>
                <span className="muted small">{fmtSize(p.file.size)}</span>
                <button type="button" className="link small" onClick={() => setPending((all) => all.filter((_, j) => j !== i))}>빼기</button>
              </div>
            ))}
          </fieldset>
        )}

        <fieldset>
          <legend>입사 전 학력(선택) <button type="button" className="link small" onClick={edu.add}>+ 추가</button></legend>
          {edu.items.map((it, i) => (
            <div className="row-item" key={i}>
              <input aria-label="학교명" placeholder="학교명 *" value={it.school} onChange={(e) => edu.update(i, { school: e.target.value })} required />
              <input aria-label="전공" placeholder="전공" value={it.major ?? ""} onChange={(e) => edu.update(i, { major: v(e.target.value) })} />
              <label className="inline">졸업<input aria-label="졸업 연월" type="month" value={it.graduated_ym ?? ""} onChange={(e) => edu.update(i, { graduated_ym: v(e.target.value) })} /></label>
              <button type="button" className="link small" onClick={() => edu.remove(i)}>삭제</button>
            </div>
          ))}
        </fieldset>

        <fieldset>
          <legend>입사 전 경력(선택) <button type="button" className="link small" onClick={car.add}>+ 추가</button></legend>
          {car.items.map((it, i) => (
            <div className="row-item" key={i}>
              <input aria-label="회사명" placeholder="회사명 *" value={it.company} onChange={(e) => car.update(i, { company: e.target.value })} required />
              <input aria-label="보직" placeholder="보직" value={it.position ?? ""} onChange={(e) => car.update(i, { position: v(e.target.value) })} />
              <input aria-label="시작 연월" type="month" value={it.start_ym ?? ""} onChange={(e) => car.update(i, { start_ym: v(e.target.value) })} />
              <span>~</span>
              <input aria-label="종료 연월" type="month" value={it.end_ym ?? ""} onChange={(e) => car.update(i, { end_ym: v(e.target.value) })} />
              <button type="button" className="link small" onClick={() => car.remove(i)}>삭제</button>
            </div>
          ))}
        </fieldset>

        <fieldset>
          <legend>메모</legend>
          <textarea rows={3} value={form.memo ?? ""} onChange={(e) => set("memo", v(e.target.value))} />
        </fieldset>

        {error && <p className="error" role="alert">{error}</p>}
        <div className="form-actions">
          <button disabled={busy}>{busy ? "저장 중…" : cardId ? "저장" : "등록"}</button>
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
