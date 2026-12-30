import { Navigate, Route, Routes } from "react-router-dom";
import Layout from "./components/Layout";
import Dashboard from "./pages/Dashboard";
import Runs from "./pages/Runs";
import NewRun from "./pages/NewRun";
import RunDetail from "./pages/RunDetail";
import Recipes from "./pages/Recipes";
import NewRecipe from "./pages/NewRecipe";
import RecipeDetail from "./pages/RecipeDetail";
import Suites from "./pages/Suites";
import NewSuite from "./pages/NewSuite";
import SuiteDetail from "./pages/SuiteDetail";
import Rate from "./pages/Rate";
import Leaderboard from "./pages/Leaderboard";

export default function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route path="/" element={<Dashboard />} />
        <Route path="/runs" element={<Runs />} />
        <Route path="/runs/new" element={<NewRun />} />
        <Route path="/runs/:id" element={<RunDetail />} />
        <Route path="/recipes" element={<Recipes />} />
        <Route path="/recipes/new" element={<NewRecipe />} />
        <Route path="/recipes/:id" element={<RecipeDetail />} />
        <Route path="/suites" element={<Suites />} />
        <Route path="/suites/new" element={<NewSuite />} />
        <Route path="/suites/:id" element={<SuiteDetail />} />
        <Route path="/rate" element={<Rate />} />
        <Route path="/leaderboard" element={<Leaderboard />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}
