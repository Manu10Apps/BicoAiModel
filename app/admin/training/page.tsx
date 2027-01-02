import { cookies } from "next/headers";
import { proxyAdmin, ADMIN_COOKIE } from "../../api/admin/proxy";
import AdminTrainingDashboard from "./dashboard";

export const runtime = "nodejs";

export default async function TrainingAdminPage() {
  const token = (await cookies()).get(ADMIN_COOKIE)?.value || "";
  if (!token) return <AdminTrainingDashboard authenticated={false} />;

  try {
    const response = await proxyAdmin("status", token);
    if (!response.ok) return <AdminTrainingDashboard authenticated={false} loginMessage="The administrator token was rejected or internal tools are not configured." />;
    return <AdminTrainingDashboard authenticated />;
  } catch {
    return <AdminTrainingDashboard authenticated={false} loginMessage="The internal training service is unavailable." />;
  }
}
