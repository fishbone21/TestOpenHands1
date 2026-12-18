import { useEffect, useState } from "react";
import { api, Department } from "../api";

/** 설정 > 부서 목록. activeOnly면 새로 배정할 수 있는(사용 중인) 부서만 */
export function useDepartments(activeOnly = false): Department[] {
  const [list, setList] = useState<Department[]>([]);
  useEffect(() => {
    api<Department[]>("GET", "/api/departments").then(setList).catch(() => undefined);
  }, []);
  return activeOnly ? list.filter((d) => d.active) : list;
}

/** 부서 선택 상자 옵션. 현재 값이 목록에 없거나 사용 안 함이어도 보이게 한다 */
export function departmentOptions(list: Department[], current?: string): string[] {
  const names = list.filter((d) => d.active).map((d) => d.name);
  if (current && !names.includes(current)) names.unshift(current);
  return names;
}
