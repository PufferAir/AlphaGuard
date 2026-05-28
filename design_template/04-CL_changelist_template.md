<p>这是一份基于软件工程实践整理的 <strong>CL（Changelist）标准规范</strong>。该规范旨在通过标准化代码变更流程，提升代码库的可读性、可维护性及团队协作效率。</p>
<hr>
<h1>CL (Changelist) 标准规范</h1>
<h2>1. 定义与核心目标</h2>
<ul>
<li><strong>定义</strong>：CL 是指提交到版本控制系统或正在进行代码评审的一个完整且独立的变更单元。</li>
<li><strong>核心目标</strong>：提升代码的可读性和可维护性，降低系统的长期技术债。</li>
</ul>
<h2>2. 规模准则：保持小而美</h2>
<ul>
<li><strong>单一主题</strong>：一个 CL 应该只专注于解决一个问题或实现一个具体的行为。</li>
<li><strong>行数限制</strong>：建议将 CL 的规模限制在 <strong>200 行代码以内</strong>。</li>
<li><strong>原子性</strong>：变更应该是原子的。如果需要回滚，该 CL 应该能被安全撤销而不影响其他功能。</li>
<li><strong>优势</strong>：小变更评审更快、Bug 更容易定位、合并冲突更少。</li>
</ul>
<h2>3. CL 描述规范</h2>
<p>CL 描述是该变更的永久历史记录，必须包含“做了什么（What）”以及“为什么做（Why）”。</p>
<ul>
<li><strong>首行摘要（黄金位置）</strong>：
<ul>
<li>第一行必须是高度概括的摘要，说明变更类型（如 <code>[Bug Fix]</code>、<code>[Cleanup]</code>）。</li>
<li>摘要会作为邮件主题和代码搜索工具的索引行。</li>
</ul>
</li>
<li><strong>详细正文</strong>：
<ul>
<li>深入说明修改的具体内容和动机。</li>
<li>严禁使用“Bug fix”或“Update”等无意义的描述。</li>
</ul>
</li>
<li><strong>列表枚举</strong>：
<ul>
<li>如果包含多个相关修改点，请使用 1, 2, 3... 列表枚举。</li>
</ul>
</li>
<li><strong>上下文关联</strong>：
<ul>
<li>必须包含关联的 Bug ID（如 <code>Fixes bug #12345</code>）以及设计文档的链接。</li>
</ul>
</li>
</ul>
<h2>4. 质量与测试要求 (Beyoncé 法则)</h2>
<ul>
<li><strong>必备测试</strong>：遵循 <strong>Beyoncé 法则</strong>——“如果你喜欢它（指该功能），就应该为它加上测试”。</li>
<li><strong>测试完整性</strong>：每一个公共 API 路径都应该有对应的单元测试。</li>
<li><strong>自动化验证</strong>：在发送评审前，作者应利用自动化工具（如静态分析 Tricorder、预提交检查 Presubmit）清理格式问题和低级错误。</li>
</ul>
<h2>5. 代码评审与审批流程</h2>
<p>每个 CL 必须在提交前通过三个维度的审批（通常由一人或多人完成）：</p>
<ol>
<li><strong>LGTM (Looks Good To Me)</strong>：由另一位工程师认可代码的正确性与逻辑。</li>
<li><strong>Approval (Owners)</strong>：由该目录的所有者确认变更符合该项目的架构方向。</li>
<li><strong>Readability (可读性)</strong>：由具备该语言“可读性认证”的专家确认代码符合公司统一的风格指南和最佳实践。</li>
</ol>
<h2>6. 文档与注释</h2>
<ul>
<li><strong>更新文档</strong>：如果变更涉及 API 修改或复杂的业务逻辑，必须同步更新相关的 <code>g3doc</code> 文档或注释。</li>
<li><strong>意图注释</strong>：代码注释应侧重于解释“为什么这样实现”，而非复述代码在做什么。</li>
<li><strong>同步性</strong>：如果在评审过程中改变了设计逻辑，必须同步更新 CL 描述，确保历史记录的准确性。</li>
</ul>
<h2>7. 行为准则与效率</h2>
<ul>
<li><strong>及时反馈</strong>：评审者应在 24 小时内给出回复。</li>
<li><strong>专业与尊重</strong>：评审意见应针对代码而非个人。提问应本着“求知”而非“指责”的态度。</li>
<li><strong>处理评论</strong>：作者必须将评审者的每一条评论视为 TODO 项，要么修改代码，要么回复说明理由，不可忽视任何反馈。</li>
</ul>
<hr>
<p><strong>编写建议：</strong> 始终假设读这份描述的人是六个月后的你自己或是一个对本项目完全不熟悉的同事，为阅读者进行优化。</p>
