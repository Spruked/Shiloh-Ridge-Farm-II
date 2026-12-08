import { useState, useEffect } from "react";
import { Link } from "react-router-dom";
import axios from "axios";
import { Button } from "../../components/ui/buttons";
import { Input } from "../../components/ui/input";
import { Label } from "../../components/ui/label";
import { Textarea } from "../../components/ui/textarea";
import { toast } from "sonner";
import { getApiBaseUrl } from "../../lib/backend";

const API = getApiBaseUrl();

// Owner-provided farm history; loaded as an editable draft, never automatically published.
const FARM_ABOUT_CONTENT = {
  "title": "About Shiloh Ridge Farm — Missouri Katahdin Sheep Breeders",
  "content": "Shiloh Ridge Farm is a working livestock farm established in 2010 on ten acres in Maitland, Missouri. Owner Dominic “Sonny” Hanway raises Katahdin hair sheep with a focus on sound genetics, maternal performance, adaptability and responsible animal care. The farm has also raised chickens, hogs and other livestock and pets over the years.\n\nOur sheep are primarily grass-fed, with supplemental grain as needed. Antibiotics are not used routinely; animals receive necessary treatment when ill or injured. Great Pyrenees livestock guardian dogs protect the flock, including descendants of Shep, the beloved guardian who inspired our website assistant.",
  "mission": "Integrity is the Backbone, Honesty the Muscle. Our mission is to raise healthy, productive livestock with respect for the animals and the land. We value accurate lineage and health records, responsible breeding decisions, rotational pasture management and honest communication with buyers. We aim to combine traditional husbandry with modern tools for transparent livestock documentation.",
  "history": "Sonny once attended a livestock auction intending to buy goats, but accidentally purchased Katahdin lambs instead. Fascinated by the breed, he studied its origins and characteristics and developed a passion for raising Katahdins. Over the years, he has managed as many as 160 hogs. His sheep flock has grown to approximately 50 animals, with breeding and lambing continuing each year. The Great Pyrenees guardians watch over the flock even when Sonny is away, standing between predators and lambs and pursuing coyotes when necessary. From an unexpected purchase to an enduring commitment, Shiloh Ridge Farm reflects the value of learning, hard work and pride in caring for livestock."
};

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
      const token = localStorage.getItem("admin_token");

      // Skip API call in demo mode
      if (token === "demo-token-2025") {
        const savedContent = localStorage.getItem('admin_about_content');
        if (savedContent) {
          const parsedContent = JSON.parse(savedContent);
          setFormData(parsedContent);
        } else {
          // Demo data
          const demoContent = { ...FARM_ABOUT_CONTENT };
          setFormData(demoContent);
          localStorage.setItem('admin_about_content', JSON.stringify(demoContent));
        }
        setLoading(false);
        return;
      }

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

      // Demo mode handling
      if (token === "demo-token-2025") {
        localStorage.setItem('admin_about_content', JSON.stringify(formData));
        toast.success("About page updated successfully! (Demo mode)");
        return;
      }

      await axios.put(`${API}/about`, formData, {
        headers: { Authorization: `Bearer ${token}` }
      });
      toast.success("About page updated successfully!");
    } catch (error) {
      console.error("Error updating about content:", error);
      toast.error("Failed to update about page");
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

      <form onSubmit={handleSubmit} className="space-y-6">
        <div className="rounded-lg border border-[#e7eddc] p-4">
          <p className="mb-3 text-sm text-gray-700">Load the consolidated farm history into this form for review. Your published content will not change until you select Update About Page.</p>
          <Button type="button" variant="outline" onClick={() => { if (window.confirm("Replace the current form draft with the consolidated farm history?")) setFormData({ ...FARM_ABOUT_CONTENT }); }}>Load Farm History</Button>
        </div>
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
