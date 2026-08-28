import { Navigate, Route, Routes } from "react-router-dom";
import App from "./App";
import EvidencePage from "./components/EvidencePage";

/** Client routes: ops dashboard at "/", public proof trail at "/claims/:id". */
export default function AppRoutes() {
  return (
    <Routes>
      <Route path="/" element={<App />} />
      <Route path="/claims/:claimId" element={<EvidencePage />} />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
