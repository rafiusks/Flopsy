import { useCallback, useRef, useState } from "react";
import { ToastData } from "../components/Toast";

export type AddToast = (toast: Omit<ToastData, "id">) => string;

export function useToasts() {
  const [toasts, setToasts] = useState<ToastData[]>([]);
  const toastIdCounter = useRef(0);

  const addToast = useCallback<AddToast>((toast) => {
    toastIdCounter.current += 1;
    const id = `t${toastIdCounter.current}`;
    setToasts((prev) => [...prev, { ...toast, id }]);
    return id;
  }, []);

  const dismissToast = useCallback((id: string) => {
    setToasts((prev) => prev.filter((t) => t.id !== id));
  }, []);

  return { toasts, addToast, dismissToast };
}
