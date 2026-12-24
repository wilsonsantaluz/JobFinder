export interface JobItem {
  id: number;
  title: string;
  company: string;
  location: string;
  city: string;
  uf: string;
  country: string;
  remote: string;
  family: string;
  seniority: string;
  tags: string[];
  url: string;
  posted_at: number | null;
  first_seen: number;
  last_seen: number;
  is_new: boolean;
  seen: boolean;
  comments_count: number;
}

export interface JobListResponse {
  total: number;
  page: number;
  page_size: number;
  items: JobItem[];
}

export interface CommentItem {
  id: number;
  user_id: number;
  nickname: string;
  body: string;
  created_at: number;
  is_mine: boolean;
}

export interface VisitInfo {
  first_view: number;
  last_view: number;
  views: number;
  clicked_at: number | null;
  applied_at: number | null;
}

export interface JobDetail extends JobItem {
  status: string;
  closed_at: number | null;
  ats: string;
  department: string;
  description: string;
  can_apply: boolean;
  visit: VisitInfo | null;
  comments_enabled: boolean;
  comments: CommentItem[];
}

export interface CityFacet {
  key: string;
  name: string;
  count: number;
}

export interface FacetsResponse {
  familia: Record<string, number>;
  nivel: Record<string, number>;
  modo: Record<string, number>;
  pais: { br: number; global: number; exterior: number };
  uf: Record<string, number>;
  cidades: CityFacet[];
  total: number;
  companies: number;
  last_checked: number | null;
  new_24h: number;
  labels: {
    familia: Record<string, string>;
    nivel: Record<string, string>;
    modo: Record<string, string>;
    uf: Record<string, string>;
  };
}

export interface CompanyItem {
  company: string;
  count: number;
  latest: number | null;
}

export interface UserInfo {
  id: number;
  email: string;
  nickname: string;
  banned: boolean;
  is_owner?: boolean;
}

export interface ProfileResponse {
  profile: Record<string, unknown>;
  updated_at: number | null;
}

export interface AuthStateResponse {
  accounts_enabled: boolean;
  user: UserInfo | null;
  csrf_token: string;
  turnstile_sitekey: string;
  min_password: number;
  max_password: number;
  comment_min: number;
  comment_max: number;
}

export interface AuthResultResponse {
  user: UserInfo;
  csrf_token: string;
  recovery_code?: string | null;
}

export interface HistoryItem {
  posting_id: number;
  title: string;
  company: string;
  location: string;
  url: string;
  first_view: number;
  last_view: number;
  views: number;
  clicked_at: number | null;
  applied_at: number | null;
  status: "open" | "closed" | "removed";
}

export interface HistoryResponse {
  total: number;
  page: number;
  page_size: number;
  counts: { viewed: number; opened: number; applied: number };
  items: HistoryItem[];
}

export interface DashboardMetrics {
  companies: number;
  visited: number;
  career_sources: number;
  native_jobs: number;
  board_jobs: number;
  queue: Record<string, number>;
  leads: Record<string, number>;
  company_states: Record<string, number>;
  native_states: Record<string, number>;
  board_states: Record<string, number>;
  postings: Record<string, number>;
  ats_boards: Record<string, number>;
}

export interface CatalogCycle {
  id: number;
  started_at: number;
  finished_at: number | null;
  tasks_processed: number;
  new_companies: number;
  visited: number;
}

export interface DashboardOverviewResponse {
  metrics: DashboardMetrics;
  cycles: CatalogCycle[];
  labels: Record<string, string>;
}

export interface DashboardPageResponse {
  total: number;
  page: number;
  page_size: number;
  items: Record<string, unknown>[];
}

export interface AiUsageRow {
  calls: number;
  errors: number;
  tokens_in: number;
  tokens_out: number;
}

export interface DashboardAiResponse {
  ai: AiUsageRow & {
    day: string;
    budget: number | null;
    remaining: number | null;
    percent: number | null;
    cache_entries: number;
    by_provider: (AiUsageRow & { provider: string })[];
    days: (AiUsageRow & { day: string })[];
  };
  render: {
    rendered: number;
    with_jobs: number;
    with_new_ats: number;
    errors: number;
    companies: number;
    open_rendered: number;
    last_rendered_at: number | null;
    by_via: { via: string; n: number }[];
  };
  growth: {
    open_by_ats: { ats: string; total: number; br: number | null }[];
    new_postings_24h: { ats: string; total: number; br: number | null }[];
    new_boards_24h: { ats: string; source: string; n: number }[];
    top_new_boards_24h: {
      ats: string;
      board: string;
      company: string;
      source: string;
      open_total: number | null;
      open_br: number;
    }[];
  };
}
