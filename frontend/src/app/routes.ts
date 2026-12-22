import { tr } from "../i18n/tr";

export type Role = "student" | "teacher" | "admin";
export type PageId = keyof typeof tr.pages;
export type PageRoute = {
  path: string;
  page: PageId;
  role: Role;
  icon: "book" | "folder" | "chat" | "file" | "quiz" | "calendar" | "users" | "chart";
};

// Every workspace route requires a verified session and the matching role.
export const pageRoutes: PageRoute[] = [
  {
    path: "/ogrenci/dersler",
    page: "courses",
    role: "student",
    icon: "book",
  },
  {
    path: "/ogrenci/kaynaklar",
    page: "sources",
    role: "student",
    icon: "folder",
  },
  {
    path: "/ogrenci/soru-cevap",
    page: "questions",
    role: "student",
    icon: "chat",
  },
  {
    path: "/ogrenci/ozetler",
    page: "summaries",
    role: "student",
    icon: "file",
  },
  {
    path: "/ogrenci/sinavlar",
    page: "quizzes",
    role: "student",
    icon: "quiz",
  },
  {
    path: "/ogrenci/calisma-plani",
    page: "planner",
    role: "student",
    icon: "calendar",
  },
  {
    path: "/ogretmen/ogrenciler",
    page: "teacher",
    role: "teacher",
    icon: "users",
  },
  {
    path: "/ogretmen/token-analitigi",
    page: "analytics",
    role: "teacher",
    icon: "chart",
  },
  {
    path: "/yonetici/ogrenciler",
    page: "admin",
    role: "admin",
    icon: "users",
  },
  {
    path: "/yonetici/token-analitigi",
    page: "analytics",
    role: "admin",
    icon: "chart",
  },
  {
    path: "/yonetici/hesaplar",
    page: "accounts",
    role: "admin",
    icon: "users",
  },
];

export const roleHome: Record<Role, string> = {
  student: "/ogrenci/dersler",
  teacher: "/ogretmen/ogrenciler",
  admin: "/yonetici/ogrenciler",
};
