import { t } from '../i18n';

export interface SetupStep {
  label: string;
  url?: string;
  urlLabel?: string;
}

export interface ConnectorMeta {
  connector_id: string;
  display_name: string;
  auth_type: 'oauth' | 'local' | 'bridge' | 'filesystem' | 'token';
  category: 'communication' | 'documents' | 'pim' | 'other';
  icon: string;
  color: string;
  description: string;
  unitLabel?: string;  // localized (connectors.unit.*)
  steps?: SetupStep[];
  troubleshooting?: string[];
  inputFields?: Array<{
    name: string;
    placeholder: string;
    type?: 'text' | 'password' | 'number' | 'select';
    required?: boolean;
    defaultValue?: string;
    options?: Array<{ value: string; label: string }>;
  }>;
}

export interface OAuthSetupInfo {
  provider: string;
  setup_url: string;
  setup_hint: string;
  has_credentials: boolean;
}

export interface ConnectorInfo {
  connector_id: string;
  display_name: string;
  auth_type: "oauth" | "local" | "bridge" | "filesystem" | "token";
  connected: boolean;
  auth_url?: string;
  mcp_tools?: string[];
  chunks?: number;
  oauth_setup?: OAuthSetupInfo | null;
}

export interface SyncStatus {
  state: "idle" | "syncing" | "stopping" | "paused" | "error";
  items_synced: number;
  items_total: number;
  /** Items processed in the current (or most recent) run only. `null`
   *  when no sync has been triggered through this server session yet. */
  new_items_synced?: number | null;
  /** ISO 8601 timestamp of the oldest indexed item, used to label how far
   *  back the corpus reaches ("past 3 months", "past 5 years"). `null`
   *  before anything is indexed. */
  oldest_item_date?: string | null;
  last_sync: string | null;
  error: string | null;
}

export interface ConnectRequest {
  path?: string;
  token?: string;
  code?: string;
  email?: string;
  password?: string;
  /** Non-secret connector configuration such as a weather location or RSS feeds. */
  config?: Record<string, unknown>;
  host?: string;
  port?: number;
  security?: 'tls' | 'starttls';
}

/** Response from POST /v1/connectors/{id}/connect.
 *  For OAuth connectors, pasting a Client ID / Secret pair only registers the
 *  app credentials; the backend returns `status: "oauth_required"` plus an
 *  `oauth_start` path the UI must open to run the browser consent flow that
 *  actually mints an access token (see issue #512). */
export interface ConnectResponse {
  connector_id: string;
  connected: boolean;
  status: "connected" | "pending" | "oauth_required" | "disconnected";
  oauth_start?: string;
  sync_status?: string | null;
}

export type WizardStep = "pick" | "connect" | "ingest" | "ready";

// Backward-compatible alias
export type SourceCard = ConnectorMeta;

export type ConnectorCategory = ConnectorMeta['category'];

// User-visible texts are resolved through t() by getters, so the catalog follows the
// active language at access time while consumers keep reading plain properties.
export const SOURCE_CATALOG: ConnectorMeta[] = [
  {
    connector_id: 'upload',
    get display_name() { return t('connectors.upload.name'); },
    auth_type: 'filesystem',
    category: 'other',
    icon: 'FileUp',
    color: 'text-blue-400',
    get description() { return t('connectors.upload.description'); },
    get unitLabel() { return t('connectors.unit.documents'); },
    get steps(): SetupStep[] {
      return [
        { label: t('connectors.upload.step1') },
      ];
    },
    inputFields: [],
  },
  {
    connector_id: 'gmail_imap',
    get display_name() { return t('connectors.gmail_imap.name'); },
    auth_type: 'oauth',
    category: 'communication',
    icon: 'Mail',
    color: 'text-red-400',
    get description() { return t('connectors.gmail_imap.description'); },
    get unitLabel() { return t('connectors.unit.emails'); },
    get steps(): SetupStep[] {
      return [
        { label: t('connectors.gmail_imap.step1'), url: 'https://myaccount.google.com/apppasswords', urlLabel: t('connectors.urlLabel.gmailAppPw') },
      ];
    },
    get troubleshooting(): string[] {
      return [
        t('connectors.gmail_imap.tip1'),
        t('connectors.gmail_imap.tip2'),
      ];
    },
    get inputFields(): NonNullable<ConnectorMeta['inputFields']> {
      return [
        { name: 'email', placeholder: t('connectors.placeholder.gmailEmail'), type: 'text' },
        { name: 'password', placeholder: t('connectors.placeholder.gmailPw'), type: 'password' },
      ];
    },
  },
  {
    connector_id: 'imap',
    get display_name() { return t('connectors.imap.name'); },
    auth_type: 'oauth',
    category: 'communication',
    icon: 'Mail',
    color: 'text-amber-400',
    get description() { return t('connectors.imap.description'); },
    get unitLabel() { return t('connectors.unit.emails'); },
    get steps(): SetupStep[] {
      return [
        { label: t('connectors.imap.step1') },
      ];
    },
    get troubleshooting(): string[] {
      return [
        t('connectors.imap.tip1'),
        t('connectors.imap.tip2'),
        t('connectors.imap.tip3'),
      ];
    },
    get inputFields(): NonNullable<ConnectorMeta['inputFields']> {
      return [
        { name: 'email', placeholder: t('connectors.placeholder.imapEmail'), type: 'text' },
        { name: 'password', placeholder: t('connectors.placeholder.imapPw'), type: 'password' },
        { name: 'host', placeholder: t('connectors.placeholder.imapHost'), type: 'text', required: false },
        { name: 'port', placeholder: t('connectors.placeholder.imapPort'), type: 'number', required: false },
        { name: 'security', placeholder: t('connectors.placeholder.imapSecurity'), type: 'select', defaultValue: 'tls', options: [{ value: 'tls', label: t('connectors.option.tls') }, { value: 'starttls', label: t('connectors.option.starttls') }] },
      ];
    },
  },
  {
    connector_id: 'slack',
    get display_name() { return t('connectors.slack.name'); },
    auth_type: 'oauth',
    category: 'communication',
    icon: 'Hash',
    color: 'text-purple-400',
    get description() { return t('connectors.slack.description'); },
    get unitLabel() { return t('connectors.unit.messages'); },
    get steps(): SetupStep[] {
      return [
        { label: t('connectors.slack.step1'), url: 'https://api.slack.com/apps', urlLabel: t('connectors.urlLabel.slackApps') },
        { label: t('connectors.slack.step2') },
        { label: t('connectors.slack.step3') },
        { label: t('connectors.slack.step4') },
        { label: t('connectors.slack.step5') },
        { label: t('connectors.slack.step6'), url: 'https://github.com/open-jarvis/OpenJarvis/blob/main/assets/openjarvis-slack-icon.jpg', urlLabel: t('connectors.urlLabel.downloadIcon') },
      ];
    },
    get inputFields(): NonNullable<ConnectorMeta['inputFields']> {
      return [
        { name: 'token', placeholder: t('connectors.placeholder.slackToken'), type: 'password' },
      ];
    },
  },
  {
    connector_id: 'notion',
    get display_name() { return t('connectors.notion.name'); },
    auth_type: 'oauth',
    category: 'documents',
    icon: 'FileText',
    color: 'text-gray-300',
    get description() { return t('connectors.notion.description'); },
    get unitLabel() { return t('connectors.unit.pages'); },
    get steps(): SetupStep[] {
      return [
        { label: t('connectors.notion.step1'), url: 'https://www.notion.so/profile/integrations', urlLabel: t('connectors.urlLabel.notionIntegrations') },
        { label: t('connectors.notion.step2') },
        { label: t('connectors.notion.step3') },
        { label: t('connectors.notion.step4') },
      ];
    },
    get inputFields(): NonNullable<ConnectorMeta['inputFields']> {
      return [
        { name: 'token', placeholder: t('connectors.placeholder.notionToken'), type: 'password' },
      ];
    },
  },
  {
    connector_id: 'granola',
    get display_name() { return t('connectors.granola.name'); },
    auth_type: 'oauth',
    category: 'documents',
    icon: 'Mic',
    color: 'text-amber-400',
    get description() { return t('connectors.granola.description'); },
    get unitLabel() { return t('connectors.unit.meeting'); },
    get steps(): SetupStep[] {
      return [
        { label: t('connectors.granola.step1') },
        { label: t('connectors.granola.step2') },
      ];
    },
    get inputFields(): NonNullable<ConnectorMeta['inputFields']> {
      return [
        { name: 'token', placeholder: t('connectors.placeholder.granolaToken'), type: 'password' },
      ];
    },
  },
  {
    connector_id: 'imessage',
    get display_name() { return t('connectors.imessage.name'); },
    auth_type: 'local',
    category: 'communication',
    icon: 'MessageSquare',
    color: 'text-green-400',
    get description() { return t('connectors.imessage.description'); },
    get unitLabel() { return t('connectors.unit.messages'); },
    get steps(): SetupStep[] {
      return [
        { label: t('connectors.fda.step1') },
        { label: t('connectors.fda.step2') },
        { label: t('connectors.imessage.step3') },
      ];
    },
  },
  {
    connector_id: 'obsidian',
    get display_name() { return t('connectors.obsidian.name'); },
    auth_type: 'filesystem',
    category: 'documents',
    icon: 'FolderOpen',
    color: 'text-purple-300',
    get description() { return t('connectors.obsidian.description'); },
    get unitLabel() { return t('connectors.unit.notes'); },
    get steps(): SetupStep[] {
      return [
        { label: t('connectors.obsidian.step1') },
        { label: t('connectors.obsidian.step2') },
        { label: t('connectors.obsidian.step3') },
      ];
    },
    get inputFields(): NonNullable<ConnectorMeta['inputFields']> {
      return [
        { name: 'path', placeholder: t('connectors.placeholder.obsidianPath'), type: 'text' },
      ];
    },
  },
  {
    connector_id: 'folder',
    get display_name() { return t('connectors.folder.name'); },
    auth_type: 'filesystem',
    category: 'documents',
    icon: 'FolderOpen',
    color: 'text-amber-300',
    get description() { return t('connectors.folder.description'); },
    get unitLabel() { return t('connectors.unit.files'); },
    get steps(): SetupStep[] {
      return [
        { label: t('connectors.folder.step1') },
        { label: t('connectors.folder.step2') },
      ];
    },
    get inputFields(): NonNullable<ConnectorMeta['inputFields']> {
      return [
        { name: 'path', placeholder: t('connectors.placeholder.folderPath'), type: 'text' },
      ];
    },
  },
  {
    connector_id: 'gdrive',
    get display_name() { return t('connectors.gdrive.name'); },
    auth_type: 'oauth',
    category: 'documents',
    icon: 'FolderOpen',
    color: 'text-blue-400',
    get description() { return t('connectors.gdrive.description'); },
    get unitLabel() { return t('connectors.unit.files'); },
    get steps(): SetupStep[] {
      return [
        { label: t('connectors.gdrive.step1'), url: 'https://console.cloud.google.com/projectcreate', urlLabel: t('connectors.urlLabel.createProject') },
        { label: t('connectors.gdrive.step2'), url: 'https://console.cloud.google.com/apis/library/drive.googleapis.com', urlLabel: t('connectors.urlLabel.enableDrive') },
        { label: t('connectors.gdrive.step3'), url: 'https://console.cloud.google.com/apis/credentials', urlLabel: t('connectors.urlLabel.openCredentials') },
        { label: t('connectors.gdrive.step4') },
      ];
    },
    get inputFields(): NonNullable<ConnectorMeta['inputFields']> {
      return [
        { name: 'email', placeholder: t('connectors.placeholder.gdriveClientId'), type: 'text' },
        { name: 'password', placeholder: t('connectors.placeholder.clientSecret'), type: 'password' },
      ];
    },
  },
  {
    connector_id: 'gcalendar',
    get display_name() { return t('connectors.gcalendar.name'); },
    auth_type: 'oauth',
    category: 'pim',
    icon: 'Calendar',
    color: 'text-blue-400',
    get description() { return t('connectors.gcalendar.description'); },
    get unitLabel() { return t('connectors.unit.events'); },
    get steps(): SetupStep[] {
      return [
        { label: t('connectors.gcalendar.step1'), url: 'https://console.cloud.google.com/projectcreate', urlLabel: t('connectors.urlLabel.openConsole') },
        { label: t('connectors.gcalendar.step2'), url: 'https://console.cloud.google.com/apis/library/calendar-json.googleapis.com', urlLabel: t('connectors.urlLabel.enableCalendar') },
        { label: t('connectors.gcalendar.step3'), url: 'https://console.cloud.google.com/apis/credentials', urlLabel: t('connectors.urlLabel.openCredentials') },
        { label: t('connectors.gcalendar.step4') },
      ];
    },
    get inputFields(): NonNullable<ConnectorMeta['inputFields']> {
      return [
        { name: 'email', placeholder: t('connectors.placeholder.clientId'), type: 'text' },
        { name: 'password', placeholder: t('connectors.placeholder.clientSecret'), type: 'password' },
      ];
    },
  },
  {
    connector_id: 'gcontacts',
    get display_name() { return t('connectors.gcontacts.name'); },
    auth_type: 'oauth',
    category: 'pim',
    icon: 'Users',
    color: 'text-blue-400',
    get description() { return t('connectors.gcontacts.description'); },
    get unitLabel() { return t('connectors.unit.contacts'); },
    get steps(): SetupStep[] {
      return [
        { label: t('connectors.gcontacts.step1'), url: 'https://console.cloud.google.com/projectcreate', urlLabel: t('connectors.urlLabel.openConsole') },
        { label: t('connectors.gcontacts.step2'), url: 'https://console.cloud.google.com/apis/library/people.googleapis.com', urlLabel: t('connectors.urlLabel.enablePeople') },
        { label: t('connectors.gcontacts.step3'), url: 'https://console.cloud.google.com/apis/credentials', urlLabel: t('connectors.urlLabel.openCredentials') },
        { label: t('connectors.gcontacts.step4') },
      ];
    },
    get inputFields(): NonNullable<ConnectorMeta['inputFields']> {
      return [
        { name: 'email', placeholder: t('connectors.placeholder.clientId'), type: 'text' },
        { name: 'password', placeholder: t('connectors.placeholder.clientSecret'), type: 'password' },
      ];
    },
  },
  {
    connector_id: 'apple_notes',
    get display_name() { return t('connectors.apple_notes.name'); },
    auth_type: 'local',
    category: 'documents',
    icon: 'FileText',
    color: 'text-yellow-400',
    get description() { return t('connectors.apple_notes.description'); },
    get unitLabel() { return t('connectors.unit.notes'); },
    get steps(): SetupStep[] {
      return [
        { label: t('connectors.fda.step1') },
        { label: t('connectors.fda.step2') },
        { label: t('connectors.apple_notes.step3') },
      ];
    },
  },
  {
    connector_id: 'apple_contacts',
    get display_name() { return t('connectors.apple_contacts.name'); },
    auth_type: 'local',
    category: 'pim',
    icon: 'Users',
    color: 'text-orange-400',
    get description() { return t('connectors.apple_contacts.description'); },
    get unitLabel() { return t('connectors.unit.contacts'); },
    get steps(): SetupStep[] {
      return [
        { label: t('connectors.fda.step1') },
        { label: t('connectors.fda.step2') },
        { label: t('connectors.apple_contacts.step3') },
      ];
    },
  },
  {
    connector_id: 'outlook',
    get display_name() { return t('connectors.outlook.name'); },
    auth_type: 'oauth',
    category: 'communication',
    icon: 'Mail',
    color: 'text-blue-400',
    get description() { return t('connectors.outlook.description'); },
    get unitLabel() { return t('connectors.unit.emails'); },
    get steps(): SetupStep[] {
      return [
        { label: t('connectors.outlook.step1'), url: 'https://portal.azure.com/#view/Microsoft_AAD_RegisteredApps/ApplicationsListBlade', urlLabel: t('connectors.urlLabel.azureApps') },
        { label: t('connectors.outlook.step2') },
        { label: t('connectors.outlook.step3') },
        { label: t('connectors.outlook.step4') },
      ];
    },
    get inputFields(): NonNullable<ConnectorMeta['inputFields']> {
      return [
        { name: 'email', placeholder: t('connectors.placeholder.outlookId'), type: 'text' },
        { name: 'password', placeholder: t('connectors.placeholder.outlookSecret'), type: 'password' },
      ];
    },
  },
  {
    connector_id: 'dropbox',
    get display_name() { return t('connectors.dropbox.name'); },
    auth_type: 'oauth',
    category: 'documents',
    icon: 'FolderOpen',
    color: 'text-blue-300',
    get description() { return t('connectors.dropbox.description'); },
    get unitLabel() { return t('connectors.unit.files'); },
    get steps(): SetupStep[] {
      return [
        { label: t('connectors.dropbox.step1'), url: 'https://www.dropbox.com/developers/apps/create', urlLabel: t('connectors.urlLabel.dropboxConsole') },
        { label: t('connectors.dropbox.step2') },
        { label: t('connectors.dropbox.step3') },
      ];
    },
    get inputFields(): NonNullable<ConnectorMeta['inputFields']> {
      return [
        { name: 'token', placeholder: t('connectors.placeholder.dropboxToken'), type: 'password' },
      ];
    },
  },
  {
    connector_id: 'whatsapp',
    get display_name() { return t('connectors.whatsapp.name'); },
    auth_type: 'oauth',
    category: 'communication',
    icon: 'MessageSquare',
    color: 'text-green-400',
    get description() { return t('connectors.whatsapp.description'); },
    get unitLabel() { return t('connectors.unit.messages'); },
    get steps(): SetupStep[] {
      return [
        { label: t('connectors.whatsapp.step1'), url: 'https://developers.facebook.com/apps/', urlLabel: t('connectors.urlLabel.metaPortal') },
        { label: t('connectors.whatsapp.step2') },
        { label: t('connectors.whatsapp.step3') },
      ];
    },
    get inputFields(): NonNullable<ConnectorMeta['inputFields']> {
      return [
        { name: 'token', placeholder: t('connectors.placeholder.whatsappToken'), type: 'password' },
      ];
    },
  },
];
