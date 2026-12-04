export type ServiceItem = {
  /** Must match backend SERVICE_CATALOG ids */
  id: string;
  title: string;
  description: string;
  path: string;
  icon:
    | "shield"
    | "score"
    | "finder"
    | "activity"
    | "warmup"
    | "inbox"
    | "server"
    | "pulse"
    | "dmarc"
    | "pie";
  live: boolean;
  /** Estimates / planning tools without live network data */
  preview?: boolean;
};

export type ServiceColumn = {
  id: string;
  title: string;
  items: ServiceItem[];
};

/** Flat list for route → grant lookups */
export const SERVICE_ROUTES: Record<string, string> = {
  "/verify": "verify",
  "/bulk": "bulk",
  "/services/scoring": "scoring",
  "/services/finder": "finder",
  "/services/activity": "activity",
  "/services/warmup": "warmup",
  "/services/placement": "placement",
  "/services/server-test": "server_test",
  "/services/blacklist": "blacklist",
  "/services/dmarc": "dmarc",
  "/services/deliverability": "deliverability",
};

export const SERVICES_CATALOG: ServiceColumn[] = [
  {
    id: "clean",
    title: "Clean your Email List",
    items: [
      {
        id: "verify",
        title: "Email Validation",
        description: "Clean your list and reduce bounces",
        path: "/verify",
        icon: "shield",
        live: true,
      },
      {
        id: "bulk",
        title: "Bulk Verification",
        description: "Validate CSV lists at scale",
        path: "/bulk",
        icon: "shield",
        live: true,
      },
      {
        id: "scoring",
        title: "Email Scoring",
        description: "Explainable quality & risk insights",
        path: "/services/scoring",
        icon: "score",
        live: true,
      },
      {
        id: "finder",
        title: "Email Finder",
        description: "Find likely professional email addresses",
        path: "/services/finder",
        icon: "finder",
        live: true,
      },
      {
        id: "activity",
        title: "Email Activity Data",
        description: "Estimate which emails look most active",
        path: "/services/activity",
        icon: "activity",
        live: true,
      },
    ],
  },
  {
    id: "reputation",
    title: "Build Sending Reputation",
    items: [
      {
        id: "warmup",
        title: "Email Warmup",
        description: "Establish trust with inbox providers",
        path: "/services/warmup",
        icon: "warmup",
        live: true,
        preview: true,
      },
      {
        id: "placement",
        title: "Inbox Placement Test",
        description: "See where emails land before sending",
        path: "/services/placement",
        icon: "inbox",
        live: true,
        preview: true,
      },
      {
        id: "server_test",
        title: "Email Server Testing",
        description: "Check authentication and server setup",
        path: "/services/server-test",
        icon: "server",
        live: true,
      },
    ],
  },
  {
    id: "health",
    title: "Monitor Inbox Health",
    items: [
      {
        id: "blacklist",
        title: "Blacklist Monitoring",
        description: "Detect blacklist issues instantly",
        path: "/services/blacklist",
        icon: "pulse",
        live: true,
      },
      {
        id: "dmarc",
        title: "DMARC Monitor",
        description: "Detect unauthorized email senders",
        path: "/services/dmarc",
        icon: "dmarc",
        live: true,
      },
      {
        id: "deliverability",
        title: "Deliverability Dashboard",
        description: "Track deliverability performance in real time",
        path: "/services/deliverability",
        icon: "pie",
        live: true,
      },
    ],
  },
];
