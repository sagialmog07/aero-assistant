/** The side menu of each mode (spec §3). Unknown addresses lead to a "coming soon" page. */

export interface MenuItem {
  label: string;
  path: string;
}

export interface MenuGroup {
  title?: string;
  items: MenuItem[];
}

/** `agents` is false when the server has personal agents switched off (AGENTS_ENABLED). */
export function menuFor(manager: boolean, agents = true): MenuGroup[] {
  const groups = menuWithAgents(manager);
  if (agents) return groups;
  return groups.map((group) => ({
    ...group,
    items: group.items.filter((item) => item.path !== "/approvals"),
  }));
}

function menuWithAgents(manager: boolean): MenuGroup[] {
  if (manager) {
    return [
      {
        items: [
          { label: "מסך הבית", path: "/" },
          { label: "הפרופיל שלי", path: "/profile" },
        ],
      },
      {
        title: "שבוע נוכחי",
        items: [
          { label: "תכנון שבועי", path: "/weeks/current/plan" },
          { label: "אילוצי עובדים", path: "/weeks/current/constraints" },
          { label: "המשמרות שלי", path: "/weeks/current/mine" },
        ],
      },
      {
        title: "שבוע הבא",
        items: [
          { label: "דרישות לקוח", path: "/weeks/next/demand" },
          { label: "תכנון שבועי", path: "/weeks/next/plan" },
          { label: "אילוצי עובדים", path: "/weeks/next/constraints" },
          { label: "המשמרות שלי", path: "/weeks/next/mine" },
        ],
      },
      {
        items: [
          { label: "רכבים", path: "/vehicles" },
          { label: "לוח שנה", path: "/calendar" },
          { label: "היסטוריה", path: "/history" },
          { label: "דוח משמרת", path: "/report" },
          { label: "בקשות חילוף", path: "/swaps" },
        ],
      },
      {
        title: "כלים ואתרים",
        items: [
          { label: "כלים", path: "/tools" },
          { label: "אתרים", path: "/sites" },
        ],
      },
      {
        title: "ניהול",
        items: [
          { label: "בקשות הרשמה", path: "/signups" },
          { label: "משתמשים", path: "/users" },
          { label: "סוגי משמרות", path: "/shift-types" },
          { label: "אישורים לסוכן", path: "/approvals" },
          { label: "יומן פעולות", path: "/audit-log" },
          { label: "כניסות למערכת", path: "/login-records" },
        ],
      },
    ];
  }
  return [
    { items: [{ label: "הפרופיל שלי", path: "/profile" }] },
    {
      title: "שבוע נוכחי",
      items: [
        { label: "תכנון שבועי", path: "/weeks/current/roster" },
        { label: "המשמרות שלי", path: "/weeks/current/mine" },
        { label: "האילוצים שלי", path: "/me/weeks/current" },
      ],
    },
    {
      title: "שבוע הבא",
      items: [
        { label: "תכנון שבועי", path: "/weeks/next/roster" },
        { label: "המשמרות שלי", path: "/weeks/next/mine" },
        { label: "האילוצים שלי", path: "/me/weeks/next" },
      ],
    },
    {
      items: [
        { label: "רכבים", path: "/vehicles" },
        { label: "לוח שנה", path: "/calendar" },
          { label: "היסטוריה", path: "/history" },
          { label: "דוח משמרת", path: "/report" },
          { label: "בקשות חילוף", path: "/swaps" },
      ],
    },
  ];
}
