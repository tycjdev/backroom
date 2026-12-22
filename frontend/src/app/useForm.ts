import { useState } from "react";
import { ApiError } from "../api/client";

/** Small helper: form values, field errors from the API, and a top-level error. */
export function useForm<T extends Record<string, unknown>>(initial: T) {
  const [values, setValues] = useState<T>(initial);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [formError, setFormError] = useState<string | null>(null);

  const set = <K extends keyof T>(key: K, value: T[K]) => {
    setValues((v) => ({ ...v, [key]: value }));
    if (errors[key as string]) setErrors((e) => ({ ...e, [key as string]: "" }));
  };

  const fail = (err: unknown) => {
    if (err instanceof ApiError) {
      setErrors(err.fieldErrors);
      setFormError(Object.keys(err.fieldErrors).length ? null : err.message);
    } else {
      setFormError("Something went wrong. Try again.");
    }
  };

  const reset = (next: T = initial) => {
    setValues(next);
    setErrors({});
    setFormError(null);
  };

  return { values, set, errors, formError, setFormError, fail, reset, setErrors };
}
