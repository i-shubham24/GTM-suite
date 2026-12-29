"use client";

import { useEffect, useState } from "react";

const STORAGE_KEY = "gtm_theme_mode";

export function useThemeMode() {
  const [darkMode, setDarkMode] = useState<boolean>(false);

  useEffect(() => {
    try {
      const saved = window.localStorage.getItem(STORAGE_KEY);
      if (saved === "dark") {
        setDarkMode(true);
      } else {
        setDarkMode(false);
      }
    } catch {
      setDarkMode(false);
    }
  }, []);

  useEffect(() => {
    const root = document.documentElement;
    root.classList.toggle("dark", darkMode);
    root.style.colorScheme = darkMode ? "dark" : "light";
    try {
      window.localStorage.setItem(STORAGE_KEY, darkMode ? "dark" : "light");
    } catch {
      // ignore storage failure
    }
  }, [darkMode]);

  return {
    darkMode,
    setDarkMode,
    toggleTheme: () => setDarkMode((prev) => !prev),
  };
}
