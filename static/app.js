const {createApp,ref,computed,onMounted,nextTick}=Vue;
createApp({
  setup(){
    const page=ref('login'),loading=ref(false),alert=ref({msg:'',type:''}),flash=ref({msg:'',type:''});
    const user=ref({role:null,username:null,user_id:null});
    const today=new Date().toISOString().split('T')[0];

    const lf=ref({username:'',password:''});
    const sf=ref({username:'',password:'',name:'',email:'',phone:'',department:'',cgpa:'',batch_year:new Date().getFullYear()});
    const cf=ref({username:'',password:'',name:'',hr_contact:'',website:'',description:''});
    const df=ref({drive_name:'',job_title:'',job_description:'',eligibility:'',min_cgpa:'',departments:'ALL',batch_year:'',deadline:'',salary:'',location:'',interview_type:'In-person'});

    const stats=ref({}),pendCos=ref([]),pendDrives=ref([]),adminCos=ref([]),adminStus=ref([]),allDrives=ref([]),allApps=ref([]);
    const searchQ=ref(''),searchType=ref('students'),searchResults=ref([]);
    const coPro=ref(null),coDrives=ref([]),curDrive=ref(null),driveApps=ref([]);
    const stuDrives=ref([]),appliedIds=ref([]),stuApps=ref([]),stuPro=ref(null);
    const driveDetail=ref(null),driveApplied=ref(false),driveQ=ref(''),filterDept=ref('');
    const resumeFile=ref(null),exportLoad=ref(false),exportMsg=ref(''),exportType=ref('info');

    const showAlert=(msg,type='info',ms=4000)=>{alert.value={msg,type};if(ms)setTimeout(()=>alert.value={msg:'',type:''},ms);};
    const showFlash=(msg,type='info',ms=3500)=>{flash.value={msg,type};if(ms)setTimeout(()=>flash.value={msg:'',type:''},ms);};

    const api=async(method,url,body=null,isForm=false)=>{
      const res=await fetch(url,{method,headers:isForm?{}:{'Content-Type':'application/json'},body:body?(isForm?body:JSON.stringify(body)):undefined});
      const data=await res.json();
      if(!res.ok) throw new Error(data.error||'Request failed');
      return data;
    };

    const deadlineSoon=(dl)=>(new Date(dl)-new Date())/(86400000)<=3;

    const go=async(p)=>{
      alert.value={msg:'',type:''};page.value=p;
      loading.value=true;
      try{
        if(p==='admin-dash'){
          const[s,pc,pd,st]=await Promise.all([api('GET','/api/admin/stats'),api('GET','/api/admin/pending-companies'),api('GET','/api/admin/pending-drives'),api('GET','/api/admin/students')]);
          stats.value=s;pendCos.value=pc;pendDrives.value=pd;adminStus.value=st;
          await nextTick();renderCharts(s);
        }
        if(p==='admin-cos'||p==='admin-all-cos') adminCos.value=await api('GET','/api/admin/companies');
        if(p==='admin-stus') adminStus.value=await api('GET','/api/admin/students');
        if(p==='admin-drives') allDrives.value=await api('GET','/api/admin/drives');
        if(p==='admin-apps') allApps.value=await api('GET','/api/admin/applications');
        if(p==='co-dash'){const[pr,dr]=await Promise.all([api('GET','/api/company/profile'),api('GET','/api/company/drives')]);coPro.value=pr;coDrives.value=dr;}
        if(p==='stu-dash'){const d=await api('GET','/api/student/drives');stuDrives.value=d.drives;appliedIds.value=d.applied_ids;}
        if(p==='stu-apps') stuApps.value=await api('GET','/api/student/applications');
        if(p==='stu-profile') stuPro.value=await api('GET','/api/student/profile');
      }catch(e){showFlash(e.message,'error');}
      finally{loading.value=false;}
    };

    const goDash=()=>{
      if(user.value.role==='admin') go('admin-dash');
      if(user.value.role==='company') go('co-dash');
      if(user.value.role==='student') go('stu-dash');
    };

    const renderCharts=(s)=>{
      ['statusChart','driveChart'].forEach(id=>{const c=Chart.getChart(id);if(c)c.destroy();});
      new Chart(document.getElementById('statusChart'),{type:'bar',data:{labels:['Total','Selected'],datasets:[{data:[s.applications||0,s.selected||0],backgroundColor:['#0d2b2b','#4db8b8'],borderRadius:6}]},options:{responsive:true,plugins:{legend:{display:false}},scales:{y:{beginAtZero:true}}}});
      new Chart(document.getElementById('driveChart'),{type:'doughnut',data:{labels:['Approved','Pending'],datasets:[{data:[s.approved_drives||0,(s.drives||0)-(s.approved_drives||0)],backgroundColor:['#0d2b2b','#e2e8f0']}]},options:{responsive:true,plugins:{legend:{position:'bottom'}}}});
    };

    const doLogin=async()=>{loading.value=true;try{const d=await api('POST','/api/login',lf.value);user.value={role:d.role,username:d.username,user_id:d.user_id};lf.value={username:'',password:''};goDash();}catch(e){showAlert(e.message,'error');}finally{loading.value=false;}};
    const doLogout=async()=>{await api('POST','/api/logout').catch(()=>{});user.value={role:null,username:null};go('login');};
    const checkSession=async()=>{try{const d=await api('GET','/api/me');if(d.authenticated){user.value={role:d.role,username:d.username,user_id:d.user_id};goDash();}}catch(_){}};

    const doRegStudent=async()=>{loading.value=true;try{const d=await api('POST','/api/register/student',sf.value);showAlert(d.message,'success',0);setTimeout(()=>go('login'),1800);}catch(e){showAlert(e.message,'error');}finally{loading.value=false;}};
    const doRegCompany=async()=>{loading.value=true;try{const d=await api('POST','/api/register/company',cf.value);showAlert(d.message,'success',0);setTimeout(()=>go('login'),1800);}catch(e){showAlert(e.message,'error');}finally{loading.value=false;}};

    const doSearch=async()=>{
      const url=searchType.value==='students'?`/api/admin/students?q=${encodeURIComponent(searchQ.value)}`:`/api/admin/companies?q=${encodeURIComponent(searchQ.value)}`;
      searchResults.value=await api('GET',url);
    };
    const searchStus=async()=>{adminStus.value=await api('GET',`/api/admin/students?q=${encodeURIComponent(searchQ.value)}`);};

    const coAction=async(id,action)=>{try{const d=await api('POST',`/api/admin/company/${id}/${action}`);showFlash(d.message,'success');go(page.value);}catch(e){showFlash(e.message,'error');}};
    const driveAction=async(id,action)=>{try{const d=await api('POST',`/api/admin/drive/${id}/${action}`);showFlash(d.message,'success');go(page.value);}catch(e){showFlash(e.message,'error');}};
    const stuAction=async(id,action)=>{try{const d=await api('POST',`/api/admin/student/${id}/${action}`);showFlash(d.message,'success');go(page.value);}catch(e){showFlash(e.message,'error');}};

    const doCreateDrive=async()=>{loading.value=true;try{const d=await api('POST','/api/company/drives',df.value);showAlert(d.message,'success');setTimeout(()=>go('co-dash'),1200);}catch(e){showAlert(e.message,'error');}finally{loading.value=false;}};
    const closeDrive=async(id)=>{if(!confirm('Close this drive?'))return;try{const d=await api('POST',`/api/company/drives/${id}/close`);showFlash(d.message,'info');go('co-dash');}catch(e){showFlash(e.message,'error');}};
    const viewApplicants=async(id)=>{loading.value=true;try{const d=await api('GET',`/api/company/drives/${id}/applicants`);curDrive.value=d.drive;driveApps.value=d.applicants;page.value='co-applicants';}catch(e){showFlash(e.message,'error');}finally{loading.value=false;}};
    const updateAppStatus=async(appId,status)=>{try{const d=await api('PATCH',`/api/company/application/${appId}`,{status});showFlash(d.message,'success');const i=driveApps.value.findIndex(a=>a.id===appId);if(i!==-1)driveApps.value[i].status=status;}catch(e){showFlash(e.message,'error');}};

    const filteredDrives=computed(()=>{
      let list=[...stuDrives.value];
      const q=driveQ.value.toLowerCase();
      if(q) list=list.filter(d=>d.company_name.toLowerCase().includes(q)||d.job_title.toLowerCase().includes(q)||(d.location||'').toLowerCase().includes(q));
      if(filterDept.value) list=list.filter(d=>{const dep=(d.departments||'ALL').toUpperCase();return dep==='ALL'||dep.includes(filterDept.value.toUpperCase());});
      return list;
    });

    const applyDrive=async(id)=>{try{const d=await api('POST',`/api/student/apply/${id}`);showFlash(d.message,'success');appliedIds.value.push(id);if(driveDetail.value?.id===id)driveApplied.value=true;}catch(e){showFlash(e.message,'error');}};
    const viewDrive=async(id)=>{loading.value=true;try{const d=await api('GET',`/api/student/drives/${id}`);driveDetail.value=d.drive;driveApplied.value=d.already_applied;page.value='stu-drive-detail';}catch(e){showFlash(e.message,'error');}finally{loading.value=false;}};
    const doUpdateProfile=async()=>{loading.value=true;try{await api('PATCH','/api/student/profile',{name:stuPro.value.name,email:stuPro.value.email,phone:stuPro.value.phone,department:stuPro.value.department,cgpa:stuPro.value.cgpa,batch_year:stuPro.value.batch_year});if(resumeFile.value){const fd=new FormData();fd.append('resume',resumeFile.value);const res=await fetch('/api/student/resume',{method:'POST',body:fd});const rd=await res.json();if(!res.ok)throw new Error(rd.error);stuPro.value.resume_path=rd.resume_path;resumeFile.value=null;}showAlert('Profile updated!','success');}catch(e){showAlert(e.message,'error');}finally{loading.value=false;}};
    const onResume=(e)=>{resumeFile.value=e.target.files[0]||null;};
    const exportCsv=async()=>{exportLoad.value=true;exportMsg.value='';try{const d=await api('POST','/api/student/export-csv');exportMsg.value=d.message;exportType.value='success';const poll=setInterval(async()=>{try{const s=await api('GET',`/api/student/export-status/${d.task_id}`);if(s.state==='SUCCESS'){clearInterval(poll);exportLoad.value=false;exportMsg.value='✅ Export done! Check your email.';}else if(s.state==='FAILURE'){clearInterval(poll);exportLoad.value=false;exportMsg.value='Export failed.';exportType.value='error';}}catch(_){clearInterval(poll);exportLoad.value=false;}},3000);}catch(e){exportMsg.value=e.message;exportType.value='error';exportLoad.value=false;}};

    onMounted(()=>checkSession());

    return{page,loading,alert,flash,user,today,lf,sf,cf,df,stats,pendCos,pendDrives,adminCos,adminStus,allDrives,allApps,searchQ,searchType,searchResults,coPro,coDrives,curDrive,driveApps,stuDrives,appliedIds,stuApps,stuPro,driveDetail,driveApplied,driveQ,filterDept,exportLoad,exportMsg,exportType,filteredDrives,deadlineSoon,go,doLogin,doLogout,doRegStudent,doRegCompany,doSearch,searchStus,coAction,driveAction,stuAction,doCreateDrive,closeDrive,viewApplicants,updateAppStatus,applyDrive,viewDrive,doUpdateProfile,onResume,exportCsv};
  }
}).mount('#app');
