import { useState, useEffect } from "react";
import { Link } from "react-router-dom";
import axios from "axios";
import { Button } from "../../components/ui/buttons";
import { Input } from "../../components/ui/input";
import { Label } from "../../components/ui/label";
import { Textarea } from "../../components/ui/textarea";
import { toast } from "sonner";
import { getApiBaseUrl } from "../../lib/backend";
import farmAboutContent from "../../config/farmAboutContent.json";

const API = getApiBaseUrl();

const AboutManagement = () => {
  const [formData, setFormData] = useState({
    title: "",
    content: "",
    mission: "",
    history: ""
  });
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    fetchAboutContent();
  }, []);

  const fetchAboutContent = async () => {
    try {
      const response = await axios.get(`${API}/about`);
      setFormData(response.data);
      // Save to localStorage for persistence
      localStorage.setItem('admin_about_content', JSON.stringify(response.data));
      setLoading(false);
    } catch (error) {
      console.error("Error fetching about content:", error);
      // Try to load from localStorage as fallback
      const savedContent = localStorage.getItem('admin_about_content');
      if (savedContent) {
        try {
          const parsedContent = JSON.parse(savedContent);
          setFormData(parsedContent);
        } catch (parseError) {
          console.error("Error parsing saved about content:", parseError);
        }
      }
      setLoading(false);
    }
  };

  const handleChange = (e) => {
    setFormData({ ...formData, [e.target.name]: e.target.value });
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    try {
      const token = localStorage.getItem("admin_token");

      await axios.put(`${API}/about`, formData, {
        headers: { Authorization: `Bearer ${token}` }
      });
      const saved = await axios.get(`${API}/about`, { params: { _: Date.now() } });
      const keys = ["title","content","mission","history"];
      if (!keys.every(key => String(saved.data?.[key] || "") === String(formData[key] || ""))) throw new Error("Saved content could not be verified");
      setFormData(saved.data);
      toast.success("About page updated and verified.");
    } catch (error) {
      console.error("Error updating about content:", error);
      toast.error("Update or read-back verification failed. Check the public page before retrying.");
    }
  };

  if (loading) {
    return <div className="text-center py-20" data-testid="about-management-loading">Loading...</div>;
  }

  return (
    <div className="bg-white rounded-2xl shadow-lg p-8" data-testid="about-management">
      <div className="flex justify-between items-center mb-6">
        <h2 className="text-3xl font-bold text-[#0f5132]" data-testid="about-management-title">About Page Management</h2>
        <Link to="/admin/dashboard"><Button variant="outline">Back to Dashboard</Button></Link>
      </div>

      <div className="rounded-lg border border-[#e7eddc] p-4 mb-6">
        <p className="mb-3 text-sm text-gray-700">Review the owner-provided history and select Update About Page to publish it to the farm database.</p>
        <Button type="button" variant="outline" onClick={() => { if(window.confirm("Replace this form draft with the consolidated farm history?")) setFormData({...farmAboutContent}); }}>Load Farm History</Button>
      </div>
      <form onSubmit={handleSubmit} className="space-y-6">
        <div>
          <Label htmlFor="title">Page Title</Label>
          <Input
            id="title"
            name="title"
            value={formData.title}
            onChange={handleChange}
            data-testid="about-title-input"
          />
        </div>

        <div>
          <Label htmlFor="content">Main Content</Label>
          <Textarea
            id="content"
            name="content"
            value={formData.content}
            onChange={handleChange}
            rows={6}
            data-testid="about-content-input"
          />
        </div>

        <div>
          <Label htmlFor="mission">Mission Statement</Label>
          <Textarea
            id="mission"
            name="mission"
            value={formData.mission}
            onChange={handleChange}
            rows={4}
            data-testid="about-mission-input"
          />
        </div>

        <div>
          <Label htmlFor="history">History</Label>
          <Textarea
            id="history"
            name="history"
            value={formData.history}
            onChange={handleChange}
            rows={4}
            data-testid="about-history-input"
          />
        </div>

        <Button type="submit" className="bg-[#0f5132] hover:bg-[#0a3c24] rounded-full" data-testid="about-submit-btn">
          Update About Page
        </Button>
      </form>
    </div>
  );
};

export default AboutManagement;
