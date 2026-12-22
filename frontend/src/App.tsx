import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import Layout from "@/components/Layout";
import AnalysisPage from "@/pages/AnalysisPage";
import ExplainabilityPage from "@/pages/ExplainabilityPage";
import OperationsPage from "@/pages/OperationsPage";
import OverviewPage from "@/pages/OverviewPage";
import RobotTwinPage from "@/pages/RobotTwinPage";
import SimulationPage from "@/pages/SimulationPage";

function LegacyRedirect({ to }: { to: string }) {
  const { search } = useLocation();
  return <Navigate to={`${to}${search}`} replace />;
}

export default function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<OverviewPage />} />
        <Route path="twin" element={<RobotTwinPage />} />
        <Route path="analysis" element={<AnalysisPage />} />
        <Route path="explainability" element={<ExplainabilityPage />} />
        <Route path="operations" element={<OperationsPage />} />
        <Route path="simulation" element={<SimulationPage />} />
        <Route path="telemetry" element={<LegacyRedirect to="/analysis" />} />
        <Route path="predictive-maintenance" element={<LegacyRedirect to="/analysis" />} />
        <Route path="alerts" element={<LegacyRedirect to="/operations" />} />
        <Route path="maintenance" element={<LegacyRedirect to="/operations" />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}
