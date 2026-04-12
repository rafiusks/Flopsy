import { useCallback, useEffect, useOptimistic, useState, useTransition } from "react";
import { Variable, VariableCreateRequest, VariableUpdateRequest, api } from "../lib/api";

type VariableAction =
  | { type: "create"; variable: Variable }
  | { type: "update"; variable: Variable }
  | { type: "delete"; id: string };

function variablesReducer(state: Variable[], action: VariableAction): Variable[] {
  switch (action.type) {
    case "create":
      return [...state, action.variable];
    case "update":
      return state.map((v) => (v.id === action.variable.id ? action.variable : v));
    case "delete":
      return state.filter((v) => v.id !== action.id);
  }
}

export function useLibrary() {
  const [variables, setVariables] = useState<Variable[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [optimisticVariables, applyOptimisticVariable] = useOptimistic(
    variables,
    variablesReducer,
  );
  const [, startTx] = useTransition();

  const refetch = useCallback(async () => {
    try {
      const { variables: list } = await api.library.variables.list();
      setVariables(list);
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    refetch();
  }, [refetch]);

  const createVariable = useCallback(
    (body: VariableCreateRequest) =>
      new Promise<Variable>((resolve, reject) => {
        startTx(async () => {
          const now = Math.floor(Date.now() / 1000);
          const temp: Variable = {
            id: `tmp_${Date.now()}`,
            name: body.name,
            values: body.values,
            created_at: now,
            updated_at: now,
          };
          applyOptimisticVariable({ type: "create", variable: temp });
          try {
            const real = await api.library.variables.create(body);
            setVariables((prev) => [...prev, real]);
            resolve(real);
          } catch (e) {
            await refetch();
            reject(e);
          }
        });
      }),
    [applyOptimisticVariable, refetch],
  );

  const updateVariable = useCallback(
    (id: string, body: VariableUpdateRequest) =>
      new Promise<Variable>((resolve, reject) => {
        startTx(async () => {
          const existing = variables.find((v) => v.id === id);
          if (!existing) {
            reject(new Error(`Variable ${id} not found`));
            return;
          }
          const temp: Variable = {
            ...existing,
            ...body,
            updated_at: Math.floor(Date.now() / 1000),
          };
          applyOptimisticVariable({ type: "update", variable: temp });
          try {
            const real = await api.library.variables.update(id, body);
            setVariables((prev) => prev.map((v) => (v.id === id ? real : v)));
            resolve(real);
          } catch (e) {
            await refetch();
            reject(e);
          }
        });
      }),
    [applyOptimisticVariable, refetch, variables],
  );

  const deleteVariable = useCallback(
    (id: string) =>
      new Promise<void>((resolve, reject) => {
        startTx(async () => {
          applyOptimisticVariable({ type: "delete", id });
          try {
            await api.library.variables.delete(id);
            setVariables((prev) => prev.filter((v) => v.id !== id));
            resolve();
          } catch (e) {
            await refetch();
            reject(e);
          }
        });
      }),
    [applyOptimisticVariable, refetch],
  );

  return {
    variables: optimisticVariables,
    loading,
    error,
    refetch,
    createVariable,
    updateVariable,
    deleteVariable,
  };
}
