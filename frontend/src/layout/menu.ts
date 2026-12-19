/**
 * The side menu of each mode (spec §3). A group with a title opens and closes when its title
 * is clicked. Unknown addresses lead to a "coming soon" page.
 */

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
          { label: "דרישות מחלקה", path: "/weeks/current/demand" },
          { label: "תכנון שבועי", path: "/weeks/current/plan" },
          { label: "אילוצי עובדים", path: "/weeks/current/constraints" },
          { label: "המשמרות שלי", path: "/weeks/current/mine" },
        ],
      },
      {
        title: "שבוע הבא",
        items: [
          { label: "דרישות מחלקה", path: "/weeks/next/demand" },
          { label: "תכנון שבועי", path: "/weeks/next/plan" },
          { label: "אילוצי עובדים", path: "/weeks/next/constraints" },
          { label: "המשמרות שלי", path: "/weeks/next/mine" },
        ],
      },
      OTHER_TOOLS,
      ACTIVITY,
      {
        title: "ניהול",
        items: [
          { label: "בקשות הרשמה", path: "/signups" },
          { label: "משתמשים", path: "/users" },
          { label: "סוגי משמרות", path: "/shift-types" },
          { label: "הגדרת כלים ואתרים", path: "/settings/tools-sites" },
          { label: "ניהול מטוסים", path: "/settings/aircraft" },
          { label: "אישורים לסוכן", path: "/approvals" },
          { label: "יומן פעולות", path: "/audit-log" },
          { label: "כניסות למערכת", path: "/login-records" },
        ],
      },
    ];
  }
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
    OTHER_TOOLS,
    ACTIVITY,
  ];
}

// The same for both modes.
const OTHER_TOOLS: MenuGroup = {
  title: "כלים נוספים",
  items: [
    { label: "רכבים", path: "/vehicles" },
    { label: "לוח שנה", path: "/calendar" },
    { label: "היסטוריה", path: "/history" },
    { label: "בקשות חילוף", path: "/swaps" },
  ],
};

// The day's flying work.
const ACTIVITY: MenuGroup = {
  title: "ניהול פעילות",
  items: [
    { label: "מטוסים", path: "/aircraft" },
    { label: "תיעודי גיחה", path: "/sorties" },
    { label: "דוח משמרת", path: "/report" },
    { label: "אירוע חריג", path: "/incident" },
  ],
};
